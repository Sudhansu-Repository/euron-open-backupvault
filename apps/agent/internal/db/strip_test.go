package db

import (
	"io"
	"strings"
	"testing"
)

func TestStripNewerSettings(t *testing.T) {
	in := "SET statement_timeout = 0;\nSET transaction_timeout = 0;\nCOPY t FROM stdin;\n1\\tSET transaction_timeout = 0;\n\\.\nlast without newline"
	out, err := io.ReadAll(StripNewerSettings(strings.NewReader(in)))
	if err != nil {
		t.Fatal(err)
	}
	want := "SET statement_timeout = 0;\nCOPY t FROM stdin;\n1\\tSET transaction_timeout = 0;\n\\.\nlast without newline"
	if string(out) != want {
		t.Fatalf("got %q want %q", out, want)
	}
}
