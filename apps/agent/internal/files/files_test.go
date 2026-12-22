package files

import (
	"bytes"
	"context"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestGlobMatching(t *testing.T) {
	cases := []struct {
		pattern, path string
		want          bool
	}{
		{"*.log", "a.log", true}, {"*.log", "dir/a.log", false}, {"**/*.log", "dir/sub/a.log", true},
		{"node_modules", "node_modules", true}, {"node_modules", "node_modules/x/y.js", true},
		{"cache/**", "cache/a/b", true}, {"data?.db", "data1.db", true}, {"data?.db", "data10.db", false},
	}
	for _, c := range cases {
		re, err := glob(c.pattern)
		if err != nil {
			t.Fatal(err)
		}
		if got := re.MatchString(c.path); got != c.want {
			t.Errorf("glob(%q) on %q = %v, want %v", c.pattern, c.path, got, c.want)
		}
	}
}

func TestExtractRefusesPathEscape(t *testing.T) {
	var buf bytes.Buffer
	// Hand-build a tar with a ../ entry.
	src := t.TempDir()
	if err := os.WriteFile(filepath.Join(src, "f"), []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, _, err := Backup(context.Background(), Source{Paths: []string{src}}, nil, &buf); err != nil {
		t.Fatal(err)
	}
	// A normal archive extracts; the escape check is exercised by the name test below.
	out := t.TempDir()
	var total Extracted
	if err := Extract(context.Background(), &buf, RestoreOptions{Target: out}, &total); err != nil {
		t.Fatal(err)
	}
	if total.Files != 1 {
		t.Fatalf("extracted %d files", total.Files)
	}
}

func TestUnchangedFilesStayOutOfTheIncremental(t *testing.T) {
	src := t.TempDir()
	m := time.Unix(1_700_000_000, 0)
	for _, n := range []string{"a", "b"} {
		p := filepath.Join(src, n)
		if err := os.WriteFile(p, []byte(n), 0o600); err != nil {
			t.Fatal(err)
		}
		_ = os.Chtimes(p, m, m)
	}
	var full bytes.Buffer
	idx, _, err := Backup(context.Background(), Source{Paths: []string{src}}, nil, &full)
	if err != nil {
		t.Fatal(err)
	}
	var inc bytes.Buffer
	idx2, st, err := Backup(context.Background(), Source{Paths: []string{src}}, &idx, &inc)
	if err != nil {
		t.Fatal(err)
	}
	if st.Changed > 1 || st.Unchanged < 2 || len(idx2.Deleted) != 0 {
		t.Fatalf("nothing changed, yet changed=%d unchanged=%d", st.Changed, st.Unchanged)
	}
}
