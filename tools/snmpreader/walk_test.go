package main

import (
	"net"
	"strconv"
	"testing"
	"time"

	g "github.com/gosnmp/gosnmp"
)

// agent answers every GETBULK with what next makes of the OID asked after. It returns its port.
func agent(t *testing.T, next func(string) []g.SnmpPDU) uint16 {
	t.Helper()
	conn, err := net.ListenUDP("udp", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	if err != nil {
		t.Fatal(err)
	}
	done := make(chan struct{})
	t.Cleanup(func() {
		_ = conn.Close()
		<-done
	})
	go func() {
		defer close(done)
		buf := make([]byte, 65535)
		dec := &g.GoSNMP{Version: g.Version2c}
		for {
			n, from, err := conn.ReadFromUDP(buf)
			if err != nil {
				return
			}
			q, err := dec.SnmpDecodePacket(buf[:n])
			if err != nil || len(q.Variables) == 0 {
				continue
			}
			a := &g.SnmpPacket{Version: g.Version2c, Community: q.Community, PDUType: g.GetResponse,
				RequestID: q.RequestID, Variables: next(q.Variables[0].Name)}
			if raw, err := a.MarshalMsg(); err == nil {
				_, _ = conn.WriteToUDP(raw, from)
			}
		}
	}()
	addr, _ := conn.LocalAddr().(*net.UDPAddr)
	return uint16(addr.Port)
}

// rows gives 50 rows after the one asked for, up to total.
func rows(total int) func(string) []g.SnmpPDU {
	return func(after string) []g.SnmpPDU {
		from := 0
		if i := len(".1.3.9.1."); len(after) > i && after[:i] == ".1.3.9.1." {
			from, _ = strconv.Atoi(after[i:])
		}
		var out []g.SnmpPDU
		for n := from + 1; n <= from+bulk; n++ {
			v := g.SnmpPDU{Name: ".1.3.9.1." + strconv.Itoa(n), Type: g.Integer, Value: n}
			if n > total {
				v = g.SnmpPDU{Name: ".1.3.9.2.1", Type: g.Integer, Value: 0}
			}
			out = append(out, v)
		}
		return out
	}
}

func TestWalk(t *testing.T) {
	again := func(string) []g.SnmpPDU { return []g.SnmpPDU{{Name: ".1.3.9.1.1", Type: g.Integer, Value: 1}} }
	tests := []struct {
		name  string
		next  func(string) []g.SnmpPDU
		limit int
		rows  int
		error string
	}{
		{name: "to the end of the table", next: rows(120), rows: 120},
		{name: "up to the limit", next: rows(120), limit: 7, rows: 7},
		{name: "a table without end", next: rows(1 << 30), error: "table too large"},
		{name: "a switch that repeats itself", next: again, error: "OID not increasing"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			target := Target{Host: "127.0.0.1", Port: agent(t, tt.next), Version: "2c", Community: "public", Timeout: 2}
			a := handle(Request{ID: 1, Op: "walk", Target: target, OIDs: []string{"1.3.9.1"}, Limit: tt.limit})
			closeIdle()
			if a.Error != tt.error {
				t.Fatalf("error %q, want %q", a.Error, tt.error)
			}
			if tt.error == "" && len(a.Binds) != tt.rows {
				t.Errorf("%d rows, want %d", len(a.Binds), tt.rows)
			}
		})
	}
}

func TestWalkGivesUp(t *testing.T) {
	old := maxWalk
	maxWalk = 100 * time.Millisecond
	t.Cleanup(func() { maxWalk = old })
	slow := func(after string) []g.SnmpPDU {
		time.Sleep(20 * time.Millisecond)
		return rows(1 << 30)(after)
	}
	target := Target{Host: "127.0.0.1", Port: agent(t, slow), Version: "2c", Community: "public", Timeout: 2}
	a := handle(Request{ID: 1, Op: "walk", Target: target, OIDs: []string{"1.3.9.1"}})
	closeIdle()
	if a.Error != "walk took too long" {
		t.Errorf("error %q", a.Error)
	}
}
