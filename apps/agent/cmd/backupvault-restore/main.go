// Command backupvault-restore opens a BackupVault artifact with nothing but the artifact
// file and the recovery key. It needs no control plane, no database and no network: it is
// the documented way to get your data back if everything else is gone.
//
//	backupvault-restore inspect  artifact.bva
//	backupvault-restore verify   artifact.bva            (key from BACKUPVAULT_RECOVERY_KEY or --key-file)
//	backupvault-restore extract  artifact.bva --out DIR  (a tar artifact is unpacked into DIR;
//	                                                      a database artifact becomes DIR/restore.<ext>)
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	"github.com/klauspost/compress/zstd"

	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/files"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/vault"
)

var version = "0.1.0"

func usage() {
	fmt.Fprint(os.Stderr, `backupvault-restore `+version+`

usage:
  backupvault-restore inspect <artifact>
  backupvault-restore verify  [--key-file F] <artifact>
  backupvault-restore extract [--key-file F] --out DIR <artifact>

The recovery key comes from the BACKUPVAULT_RECOVERY_KEY environment variable or
--key-file, so it never lands in your shell history. <artifact> may be - for stdin.
`)
}

func main() {
	if len(os.Args) < 2 {
		usage()
		os.Exit(2)
	}
	cmd := os.Args[1]
	fs := flag.NewFlagSet(cmd, flag.ExitOnError)
	keyFile := fs.String("key-file", "", "file holding the recovery key")
	out := fs.String("out", "", "directory to write the restored data into")
	_ = fs.Parse(os.Args[2:])
	if cmd == "version" {
		fmt.Println(version)
		return
	}
	if fs.NArg() != 1 {
		usage()
		os.Exit(2)
	}
	var err error
	switch cmd {
	case "inspect":
		err = inspect(fs.Arg(0))
	case "verify":
		err = verify(fs.Arg(0), *keyFile)
	case "extract":
		err = extract(fs.Arg(0), *keyFile, *out)
	default:
		usage()
		os.Exit(2)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "backupvault-restore:", err)
		os.Exit(1)
	}
}

func open(name string) (io.ReadCloser, error) {
	if name == "-" {
		return io.NopCloser(bufio.NewReader(os.Stdin)), nil
	}
	return os.Open(name)
}

func recoveryKey(file string) ([]byte, error) {
	text := os.Getenv("BACKUPVAULT_RECOVERY_KEY")
	if file != "" {
		raw, err := os.ReadFile(file)
		if err != nil {
			return nil, err
		}
		text = string(raw)
	}
	if strings.TrimSpace(text) == "" {
		return nil, errors.New("no recovery key: set BACKUPVAULT_RECOVERY_KEY or pass --key-file")
	}
	return vault.ParseRecoveryKey(text)
}

func inspect(name string) error {
	r, err := open(name)
	if err != nil {
		return err
	}
	defer r.Close()
	vr, err := vault.NewReader(r, func(vault.Header) ([]byte, error) { return make([]byte, vault.KeySize), nil })
	if err != nil {
		return err
	}
	b, _ := json.MarshalIndent(vr.Header, "", "  ")
	fmt.Println(string(b))
	return nil
}

func verify(name, keyFile string) error {
	kek, err := recoveryKey(keyFile)
	if err != nil {
		return err
	}
	r, err := open(name)
	if err != nil {
		return err
	}
	defer r.Close()
	h, t, err := vault.Verify(r, vault.DEKFromRecoveryKey(kek))
	if err != nil {
		return err
	}
	fmt.Printf("OK: %s artifact, %d chunks, %d bytes compressed, %d bytes of source data\n", h.Kind, t.Chunks, t.PayloadBytes, t.SourceBytes)
	return nil
}

func extract(name, keyFile, out string) error {
	if out == "" {
		return errors.New("--out is required")
	}
	kek, err := recoveryKey(keyFile)
	if err != nil {
		return err
	}
	r, err := open(name)
	if err != nil {
		return err
	}
	defer r.Close()
	vr, err := vault.NewReader(r, vault.DEKFromRecoveryKey(kek))
	if err != nil {
		return err
	}
	dec, err := zstd.NewReader(vr)
	if err != nil {
		return err
	}
	defer dec.Close()
	if err := os.MkdirAll(out, 0o750); err != nil {
		return err
	}
	switch vr.Header.Kind {
	case "tar":
		var total files.Extracted
		if err := files.Extract(context.Background(), dec, files.RestoreOptions{Target: out, Overwrite: true}, &total); err != nil {
			return err
		}
		if _, err := io.Copy(io.Discard, dec); err != nil {
			return err
		}
		fmt.Printf("restored %d files, %d directories and %d symlinks into %s\n", total.Files, total.Dirs, total.Symlinks, out)
		fmt.Println("this was one backup of a chain: for an incremental restore, extract the full backup first, then each later one in order")
		return nil
	case "pg_custom", "mysql_sql", "sqlite":
		ext := map[string]string{"pg_custom": "dump", "mysql_sql": "sql", "sqlite": "db"}[vr.Header.Kind]
		target := filepath.Join(out, "restore."+ext)
		f, err := os.OpenFile(target, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
		if err != nil {
			return err
		}
		if _, err := io.Copy(f, dec); err != nil {
			_ = f.Close()
			_ = os.Remove(target)
			return err
		}
		if err := f.Close(); err != nil {
			return err
		}
		fmt.Printf("wrote %s\n", target)
		fmt.Println(map[string]string{
			"pg_custom": "load it with: pg_restore --no-owner -d <database> " + target,
			"mysql_sql": "load it with: mysql <database> < " + target,
			"sqlite":    "it is a ready SQLite database file",
		}[vr.Header.Kind])
		return nil
	}
	return fmt.Errorf("unknown artifact kind %q", vr.Header.Kind)
}
