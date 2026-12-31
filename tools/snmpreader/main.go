// Command reader reads switches over SNMP for the app: one JSON request per line on stdin, one answer per line on
// stdout, in the order they finish. Read only: GET, GETNEXT and bulk walks. Credentials come through the pipe only and
// are never written anywhere.
package main

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"

	g "github.com/gosnmp/gosnmp"
)

const (
	bulk     = 50 // values per GETBULK, as the Python reader asks
	keepIdle = 4  // connections kept per switch: the app walks that many tables at once
	inFlight = 64 // requests worked on at once; further lines wait in the pipe
	maxLine  = 1 << 20
	maxRows  = 200_000 // a switch that never ends a table must not fill the memory
)

// maxWalk is the app's poll timeout: nobody waits for a walk that takes longer. A variable for the tests.
var maxWalk = 60 * time.Second

type Target struct {
	Host      string  `json:"host"`
	Port      uint16  `json:"port"`
	Version   string  `json:"version"`
	Community string  `json:"community"`
	User      string  `json:"user"`
	Auth      string  `json:"auth"`
	AuthKey   string  `json:"auth_key"`
	Priv      string  `json:"priv"`
	PrivKey   string  `json:"priv_key"`
	Timeout   float64 `json:"timeout"`
	Retries   int     `json:"retries"`
}

type Request struct {
	ID     uint64   `json:"id"`
	Op     string   `json:"op"` // get, next, walk
	Target Target   `json:"target"`
	OIDs   []string `json:"oids"`
	Limit  int      `json:"limit"`
}

type Answer struct {
	ID       uint64   `json:"id"`
	Binds    [][2]any `json:"binds"`
	Requests int      `json:"requests"`
	Error    string   `json:"error,omitempty"`  // no usable answer
	Status   string   `json:"status,omitempty"` // the switch answered with an SNMP error
}

var (
	auths = map[string]g.SnmpV3AuthProtocol{"none": g.NoAuth, "MD5": g.MD5, "SHA": g.SHA, "SHA224": g.SHA224,
		"SHA256": g.SHA256, "SHA384": g.SHA384, "SHA512": g.SHA512}
	privs = map[string]g.SnmpV3PrivProtocol{"none": g.NoPriv, "DES": g.DES, "AES": g.AES, "AES192": g.AES192,
		"AES256": g.AES256, "AES192C": g.AES192C, "AES256C": g.AES256C}

	poolMu sync.Mutex
	pool   = map[Target][]*g.GoSNMP{} // a connection keeps what SNMPv3 learnt about the switch (engine id and time)
)

func connect(t Target) (*g.GoSNMP, error) {
	s := &g.GoSNMP{Target: t.Host, Port: t.Port, Transport: "udp", Version: g.Version2c, Community: t.Community,
		Timeout: time.Duration(t.Timeout * float64(time.Second)), Retries: t.Retries, MaxOids: g.MaxOids}
	if t.Version == "3" {
		auth, okA := auths[t.Auth]
		priv, okP := privs[t.Priv]
		if !okA || !okP {
			return nil, errors.New("unknown SNMPv3 protocol")
		}
		flags := g.NoAuthNoPriv
		if auth != g.NoAuth {
			flags = g.AuthNoPriv
			if priv != g.NoPriv {
				flags = g.AuthPriv
			}
		}
		s.Version, s.Community, s.SecurityModel, s.MsgFlags = g.Version3, "", g.UserSecurityModel, flags
		s.SecurityParameters = &g.UsmSecurityParameters{UserName: t.User, AuthenticationProtocol: auth,
			AuthenticationPassphrase: t.AuthKey, PrivacyProtocol: priv, PrivacyPassphrase: t.PrivKey}
	}
	return s, s.Connect()
}

func take(t Target) (*g.GoSNMP, bool, error) {
	poolMu.Lock()
	if idle := pool[t]; len(idle) > 0 {
		s := idle[len(idle)-1]
		pool[t] = idle[:len(idle)-1]
		poolMu.Unlock()
		return s, true, nil
	}
	poolMu.Unlock()
	s, err := connect(t)
	return s, false, err
}

func give(t Target, s *g.GoSNMP) {
	poolMu.Lock()
	defer poolMu.Unlock()
	if len(pool[t]) < keepIdle {
		pool[t] = append(pool[t], s)
		return
	}
	closeConn(s)
}

func closeConn(s *g.GoSNMP) {
	_ = s.Conn.Close() // a UDP socket: nothing to lose and nobody to tell
}

func closeIdle() {
	poolMu.Lock()
	defer poolMu.Unlock()
	for t, idle := range pool {
		for _, s := range idle {
			closeConn(s)
		}
		delete(pool, t)
	}
}

// words puts an error into the words the app knows (snmp.explain adds its hints by them).
func words(err error) string {
	text := err.Error()
	low := strings.ToLower(text)
	switch {
	case strings.Contains(low, "timeout") || strings.Contains(low, "connection refused"):
		return "No SNMP response received before timeout"
	case strings.Contains(low, "not authentic"):
		// gosnmp drops the switch's unsigned report, so which of these it is cannot be told
		return "SNMPv3 answer not authentic (check the user name and the authentication and privacy settings)"
	case strings.Contains(low, "digest"):
		return "Wrong SNMP PDU digest"
	case strings.Contains(low, "unknown username") || strings.Contains(low, "unknown user"):
		return "Unknown USM user"
	case strings.Contains(low, "decrypt"):
		return "Ciphering services not available or decryption error"
	case strings.Contains(low, "security level"):
		return "Unsupported SNMP security level"
	}
	return text
}

// value is what Python gets: a number, {"b": bytes}, {"s": object id} or nothing.
func value(v g.SnmpPDU) any {
	switch v.Type {
	case g.NoSuchObject, g.NoSuchInstance, g.EndOfMibView, g.Null:
		return nil
	case g.ObjectIdentifier:
		return map[string]string{"s": strings.TrimPrefix(fmt.Sprint(v.Value), ".")}
	case g.IPAddress:
		if ip := net.ParseIP(fmt.Sprint(v.Value)).To4(); ip != nil {
			return map[string][]byte{"b": ip}
		}
		return map[string][]byte{"b": {}}
	}
	switch x := v.Value.(type) {
	case []byte:
		return map[string][]byte{"b": x}
	case int, uint, uint32, uint64, int32, int64:
		return x
	case nil:
		return nil
	}
	return map[string]string{"s": fmt.Sprint(v.Value)}
}

func arcs(oid string) []uint64 {
	parts := strings.Split(oid, ".")
	out := make([]uint64, len(parts))
	for i, p := range parts {
		out[i], _ = strconv.ParseUint(p, 10, 64)
	}
	return out
}

func after(a, b string) bool { // a comes after b
	x, y := arcs(a), arcs(b)
	for i := 0; i < len(x) && i < len(y); i++ {
		if x[i] != y[i] {
			return x[i] > y[i]
		}
	}
	return len(x) > len(y)
}

func walk(s *g.GoSNMP, r Request, a *Answer) error {
	base := r.OIDs[0]
	prefix, last := base+".", base
	for start := time.Now(); ; {
		if time.Since(start) > maxWalk {
			return errors.New("walk took too long")
		}
		p, err := s.GetBulk([]string{last}, 0, bulk)
		if err != nil {
			return err
		}
		a.Requests++
		if p.Error != g.NoError {
			a.Status = p.Error.String()
			return nil
		}
		if len(p.Variables) == 0 {
			return nil
		}
		for _, v := range p.Variables {
			name := strings.TrimPrefix(v.Name, ".")
			if v.Type == g.EndOfMibView || !strings.HasPrefix(name, prefix) {
				return nil
			}
			if !after(name, last) {
				return errors.New("OID not increasing")
			}
			last = name
			if got := value(v); got != nil {
				a.Binds = append(a.Binds, [2]any{name[len(prefix):], got})
			}
			if r.Limit > 0 && len(a.Binds) >= r.Limit {
				return nil
			}
			if len(a.Binds) >= maxRows {
				return errors.New("table too large")
			}
		}
	}
}

func ask(s *g.GoSNMP, r Request, a *Answer) error {
	if r.Op == "walk" {
		return walk(s, r, a)
	}
	var p *g.SnmpPacket
	var err error
	if r.Op == "next" {
		p, err = s.GetNext(r.OIDs)
	} else {
		p, err = s.Get(r.OIDs)
	}
	if err != nil {
		return err
	}
	if p.Error != g.NoError {
		a.Status = p.Error.String()
		return nil
	}
	for _, v := range p.Variables {
		if r.Op == "next" && v.Type == g.EndOfMibView {
			continue
		}
		a.Binds = append(a.Binds, [2]any{strings.TrimPrefix(v.Name, "."), value(v)})
	}
	return nil
}

// final: errors that a new connection would not change.
func final(err error) bool {
	text := strings.ToLower(err.Error())
	return strings.Contains(text, "timeout") || strings.Contains(text, "too long") || strings.Contains(text, "too large")
}

func handle(r Request) (a Answer) {
	a = Answer{ID: r.ID, Binds: [][2]any{}}
	defer func() {
		if x := recover(); x != nil { // a malformed answer must not take the reader down
			a = Answer{ID: r.ID, Binds: [][2]any{}, Error: "the answer could not be read"}
		}
	}()
	if len(r.OIDs) == 0 || (r.Op != "get" && r.Op != "next" && r.Op != "walk") {
		a.Error = "bad request"
		return a
	}
	for {
		s, reused, err := take(r.Target)
		if err != nil {
			a.Error = words(err)
			return a
		}
		a = Answer{ID: r.ID, Binds: [][2]any{}}
		if err = ask(s, r, &a); err == nil {
			give(r.Target, s)
			return a
		}
		closeConn(s)
		// a kept connection may be out of date (the switch restarted): once more with a new one, except after silence
		if !reused || final(err) {
			a.Error = words(err)
			return a
		}
	}
}

// serve answers requests until in ends, and returns when every answer is written.
func serve(in io.Reader, out io.Writer) error {
	lines := bufio.NewScanner(in)
	lines.Buffer(make([]byte, 64*1024), maxLine)
	enc := json.NewEncoder(out)
	var (
		outMu   sync.Mutex
		outErr  error
		running sync.WaitGroup
	)
	free := make(chan struct{}, inFlight)
	for lines.Scan() {
		var r Request
		if err := json.Unmarshal(lines.Bytes(), &r); err != nil {
			fmt.Fprintln(os.Stderr, "reader: a request that is not JSON was ignored")
			continue
		}
		free <- struct{}{}
		running.Add(1)
		go func() {
			defer running.Done()
			defer func() { <-free }()
			a := handle(r)
			outMu.Lock()
			defer outMu.Unlock()
			if err := enc.Encode(a); err != nil && outErr == nil {
				outErr = fmt.Errorf("writing an answer: %w", err)
			}
		}()
	}
	running.Wait()
	closeIdle()
	if err := lines.Err(); err != nil {
		return fmt.Errorf("reading requests: %w", err)
	}
	return outErr
}

func main() {
	if err := serve(os.Stdin, os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, "reader:", err) // the errors named here carry no request content
		os.Exit(1)
	}
}
