package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"reflect"
	"strings"
	"testing"

	g "github.com/gosnmp/gosnmp"
)

func TestValue(t *testing.T) {
	tests := []struct {
		name string
		in   g.SnmpPDU
		want any
	}{
		{"integer", g.SnmpPDU{Type: g.Integer, Value: -3}, -3},
		{"counter64", g.SnmpPDU{Type: g.Counter64, Value: uint64(1) << 63}, uint64(1) << 63},
		{"text", g.SnmpPDU{Type: g.OctetString, Value: []byte("a")}, map[string][]byte{"b": []byte("a")}},
		{"address", g.SnmpPDU{Type: g.IPAddress, Value: "192.0.2.1"}, map[string][]byte{"b": {192, 0, 2, 1}}},
		{"bad address", g.SnmpPDU{Type: g.IPAddress, Value: nil}, map[string][]byte{"b": {}}},
		{"object id", g.SnmpPDU{Type: g.ObjectIdentifier, Value: ".1.3.6"}, map[string]string{"s": "1.3.6"}},
		{"nothing", g.SnmpPDU{Type: g.NoSuchInstance}, nil},
		{"end", g.SnmpPDU{Type: g.EndOfMibView}, nil},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := value(tt.in); !reflect.DeepEqual(got, tt.want) {
				t.Errorf("value(%v) = %#v, want %#v", tt.in, got, tt.want)
			}
		})
	}
}

func TestAfter(t *testing.T) {
	tests := []struct {
		name, a, b string
		want       bool
	}{
		{"numbers not text", "1.3.10", "1.3.9", true},
		{"longer comes after", "1.3.1.0", "1.3.1", true},
		{"same", "1.3", "1.3", false},
		{"before", "1.2.9", "1.3", false},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := after(tt.a, tt.b); got != tt.want {
				t.Errorf("after(%q, %q) = %v, want %v", tt.a, tt.b, got, tt.want)
			}
		})
	}
}

func TestWords(t *testing.T) {
	tests := []struct{ name, in, want string }{
		{"silence", "request timeout (after 1 retries)", "No SNMP response"},
		{"closed port", "read udp: recvfrom: connection refused", "No SNMP response"},
		{"not authentic", "incoming packet is not authentic, discarding", "check the user name"},
		{"other", "something else", "something else"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := words(errors.New(tt.in)); !strings.Contains(got, tt.want) {
				t.Errorf("words(%q) = %q, want it to contain %q", tt.in, got, tt.want)
			}
		})
	}
}

func TestServeRefusesBadRequests(t *testing.T) {
	in := strings.NewReader("not json\n" +
		`{"id":1,"op":"set","oids":["1.3"]}` + "\n" +
		`{"id":2,"op":"get","oids":[]}` + "\n" +
		`{"id":3,"op":"get","oids":["1.3"],"target":{"version":"3","auth":"nonsense","priv":"AES"}}` + "\n")
	var out bytes.Buffer
	if err := serve(in, &out); err != nil {
		t.Fatal(err)
	}
	got := map[uint64]string{}
	dec := json.NewDecoder(&out)
	for dec.More() {
		var a Answer
		if err := dec.Decode(&a); err != nil {
			t.Fatal(err)
		}
		got[a.ID] = a.Error
	}
	want := map[uint64]string{1: "bad request", 2: "bad request", 3: "unknown SNMPv3 protocol"}
	if !reflect.DeepEqual(got, want) {
		t.Errorf("errors = %v, want %v", got, want)
	}
}

// Nothing that comes through the pipe may take the reader down. No request here can reach a switch: the op is refused.
func FuzzServe(f *testing.F) {
	f.Add(`{"id":1,"op":"set","oids":["1.3"]}`)
	f.Add(`{"id":-1}`)
	f.Add("[")
	f.Fuzz(func(t *testing.T, line string) {
		var r Request
		if json.Unmarshal([]byte(line), &r) == nil && (r.Op == "get" || r.Op == "next" || r.Op == "walk") {
			t.Skip()
		}
		if strings.ContainsAny(line, "\n\r") || len(line) >= maxLine {
			t.Skip()
		}
		var out bytes.Buffer
		if err := serve(strings.NewReader(line+"\n"), &out); err != nil {
			t.Fatal(err)
		}
	})
}
