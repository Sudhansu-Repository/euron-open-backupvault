package db

import "testing"

func TestNoTLSFlag(t *testing.T) {
	cases := []struct {
		engine string
		maria  bool
		want   string
	}{
		{"mysql", false, "--ssl-mode=DISABLED"},
		{"mysql", true, "--skip-ssl"},
		{"mariadb", false, "--skip-ssl"},
		{"mariadb", true, "--skip-ssl"},
	}
	for _, c := range cases {
		if got := noTLSFlag(c.engine, c.maria); got != c.want {
			t.Errorf("%s maria=%v: got %s want %s", c.engine, c.maria, got, c.want)
		}
	}
}
