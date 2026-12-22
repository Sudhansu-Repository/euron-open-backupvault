// Package files backs up directory trees as tar streams with a complete index, so a
// later run can be incremental and a restore can pick single files.
package files

import (
	"archive/tar"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"syscall"
	"time"
)

// Entry is one path in a snapshot.
type Entry struct {
	Path      string `json:"path"` // absolute path without the leading slash
	Type      string `json:"type"` // file, dir, symlink
	Mode      uint32 `json:"mode"`
	UID       int    `json:"uid"`
	GID       int    `json:"gid"`
	Size      int64  `json:"size"`
	MTime     int64  `json:"mtime"`
	SHA256    string `json:"sha256,omitempty"`
	Link      string `json:"link,omitempty"`
	InArchive bool   `json:"in_archive"`
}

// Index is the full state of the backed up tree at one run.
type Index struct {
	Entries []Entry  `json:"entries"`
	Deleted []string `json:"deleted,omitempty"` // present in the base, gone now
	Skipped int      `json:"skipped"`           // sockets, devices and unreadable files
}

// Source is what to back up.
type Source struct {
	Paths          []string `json:"paths"`
	Include        []string `json:"include"`
	Exclude        []string `json:"exclude"`
	FollowSymlinks bool     `json:"follow_symlinks"`
}

// Stats summarizes a run.
type Stats struct {
	Files, Dirs, Symlinks int
	Changed, Unchanged    int
	Bytes                 int64
}

func glob(pattern string) (*regexp.Regexp, error) {
	var b strings.Builder
	b.WriteString("^")
	p := strings.TrimPrefix(pattern, "/")
	for i := 0; i < len(p); i++ {
		switch c := p[i]; {
		case c == '*' && i+1 < len(p) && p[i+1] == '*':
			b.WriteString(".*")
			i++
			if i+1 < len(p) && p[i+1] == '/' {
				i++
			}
		case c == '*':
			b.WriteString("[^/]*")
		case c == '?':
			b.WriteString("[^/]")
		default:
			b.WriteString(regexp.QuoteMeta(string(c)))
		}
	}
	b.WriteString("(/.*)?$")
	return regexp.Compile(b.String())
}

func compileAll(patterns []string) ([]*regexp.Regexp, error) {
	var out []*regexp.Regexp
	for _, p := range patterns {
		if strings.TrimSpace(p) == "" {
			continue
		}
		re, err := glob(p)
		if err != nil {
			return nil, fmt.Errorf("invalid pattern %q: %w", p, err)
		}
		out = append(out, re)
	}
	return out, nil
}

func matchAny(res []*regexp.Regexp, rel string) bool {
	for _, re := range res {
		if re.MatchString(rel) {
			return true
		}
	}
	return false
}

func tarName(abs string) string {
	return strings.TrimPrefix(filepath.ToSlash(filepath.Clean(abs)), "/")
}

func entryFrom(abs string, info fs.FileInfo, link string) Entry {
	e := Entry{Path: tarName(abs), Mode: uint32(info.Mode().Perm()), Size: info.Size(), MTime: info.ModTime().Unix(), Link: link}
	if st, ok := info.Sys().(*syscall.Stat_t); ok {
		e.UID, e.GID = int(st.Uid), int(st.Gid)
	}
	switch {
	case info.IsDir():
		e.Type, e.Size = "dir", 0
	case info.Mode()&os.ModeSymlink != 0:
		e.Type, e.Size = "symlink", 0
	default:
		e.Type = "file"
	}
	return e
}

func unchanged(prev, cur Entry) bool {
	return prev.Type == cur.Type && prev.Size == cur.Size && prev.MTime == cur.MTime && prev.Mode == cur.Mode &&
		prev.UID == cur.UID && prev.GID == cur.GID && prev.Link == cur.Link
}

// Backup writes the changed part of src to w as tar (everything when prev is nil) and
// returns the full index of the tree.
func Backup(ctx context.Context, src Source, prev *Index, w io.Writer) (Index, Stats, error) {
	inc, err := compileAll(src.Include)
	if err != nil {
		return Index{}, Stats{}, err
	}
	exc, err := compileAll(src.Exclude)
	if err != nil {
		return Index{}, Stats{}, err
	}
	old := map[string]Entry{}
	if prev != nil {
		for _, e := range prev.Entries {
			old[e.Path] = e
		}
	}
	tw := tar.NewWriter(w)
	var idx Index
	var st Stats
	seen := map[string]bool{}
	for _, root := range src.Paths {
		root = filepath.Clean(root)
		if !filepath.IsAbs(root) {
			return idx, st, fmt.Errorf("source path %q must be absolute", root)
		}
		if _, err := os.Lstat(root); err != nil {
			return idx, st, fmt.Errorf("source path %q: %w", root, err)
		}
		err := filepath.WalkDir(root, func(p string, d fs.DirEntry, werr error) error {
			if err := ctx.Err(); err != nil {
				return err
			}
			if werr != nil {
				idx.Skipped++
				if d != nil && d.IsDir() {
					return fs.SkipDir
				}
				return nil
			}
			rel, _ := filepath.Rel(root, p)
			rel = filepath.ToSlash(rel)
			if rel != "." && matchAny(exc, rel) {
				if d.IsDir() {
					return fs.SkipDir
				}
				return nil
			}
			info, err := d.Info()
			if err != nil {
				idx.Skipped++
				return nil
			}
			link := ""
			if info.Mode()&os.ModeSymlink != 0 {
				if src.FollowSymlinks {
					if target, err := os.Stat(p); err == nil && !target.IsDir() {
						info = target
					}
				}
				if info.Mode()&os.ModeSymlink != 0 {
					link, _ = os.Readlink(p)
				}
			}
			if !info.IsDir() && info.Mode()&os.ModeSymlink == 0 && !info.Mode().IsRegular() {
				idx.Skipped++
				return nil
			}
			if len(inc) > 0 && !info.IsDir() && !matchAny(inc, rel) {
				return nil
			}
			e := entryFrom(p, info, link)
			if seen[e.Path] {
				return nil
			}
			seen[e.Path] = true
			if o, ok := old[e.Path]; ok && unchanged(o, e) {
				e.SHA256 = o.SHA256
				st.Unchanged++
				idx.Entries = append(idx.Entries, e)
				countType(&st, e)
				return nil
			}
			hdr := &tar.Header{Name: e.Path, Mode: int64(e.Mode), Uid: e.UID, Gid: e.GID, ModTime: time.Unix(e.MTime, 0), Format: tar.FormatPAX}
			switch e.Type {
			case "dir":
				hdr.Typeflag, hdr.Name = tar.TypeDir, e.Path+"/"
			case "symlink":
				hdr.Typeflag, hdr.Linkname = tar.TypeSymlink, e.Link
			default:
				hdr.Typeflag, hdr.Size = tar.TypeReg, e.Size
			}
			if err := tw.WriteHeader(hdr); err != nil {
				return err
			}
			if e.Type == "file" {
				sum, n, err := copyFile(tw, p, e.Size)
				if err != nil {
					return fmt.Errorf("%s: %w", p, err)
				}
				e.SHA256, e.Size = sum, n
				st.Bytes += n
			}
			e.InArchive = true
			st.Changed++
			countType(&st, e)
			idx.Entries = append(idx.Entries, e)
			return nil
		})
		if err != nil {
			return idx, st, err
		}
	}
	if err := tw.Close(); err != nil {
		return idx, st, err
	}
	if prev != nil {
		for p := range old {
			if !seen[p] {
				idx.Deleted = append(idx.Deleted, p)
			}
		}
		sort.Strings(idx.Deleted)
	}
	return idx, st, nil
}

func countType(st *Stats, e Entry) {
	switch e.Type {
	case "dir":
		st.Dirs++
	case "symlink":
		st.Symlinks++
	default:
		st.Files++
	}
}

// copyFile streams exactly size bytes of the file (a file that grew while it was read is
// cut at its header size, one that shrank is an error) and returns its SHA-256.
func copyFile(w io.Writer, p string, size int64) (string, int64, error) {
	f, err := os.Open(p)
	if err != nil {
		return "", 0, err
	}
	defer f.Close()
	h := sha256.New()
	n, err := io.Copy(io.MultiWriter(w, h), io.LimitReader(f, size))
	if err != nil {
		return "", n, err
	}
	if n != size {
		return "", n, errors.New("the file shrank while it was being read")
	}
	return hex.EncodeToString(h.Sum(nil)), n, nil
}

// RestoreOptions tune an extraction.
type RestoreOptions struct {
	Target    string
	Paths     []string // empty means everything; entries match as path prefixes
	Overwrite bool
}

// Extracted counts what a restore wrote.
type Extracted struct{ Files, Dirs, Symlinks int }

func wanted(paths []string, name string) bool {
	if len(paths) == 0 {
		return true
	}
	for _, p := range paths {
		p = strings.Trim(p, "/")
		if name == p || strings.HasPrefix(name, p+"/") || strings.HasPrefix(p, name+"/") {
			return true
		}
	}
	return false
}

// Extract unpacks one tar stream under opts.Target.
func Extract(ctx context.Context, r io.Reader, opts RestoreOptions, out *Extracted) error {
	root := filepath.Clean(opts.Target)
	if err := os.MkdirAll(root, 0o750); err != nil {
		return err
	}
	tr := tar.NewReader(r)
	var dirTimes []struct {
		p string
		t time.Time
	}
	for {
		if err := ctx.Err(); err != nil {
			return err
		}
		hdr, err := tr.Next()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return err
		}
		name := path.Clean(strings.TrimSuffix(hdr.Name, "/"))
		if name == "." || strings.HasPrefix(name, "../") || path.IsAbs(name) || name == ".." {
			return fmt.Errorf("refusing to extract %q: it escapes the target", hdr.Name)
		}
		if !wanted(opts.Paths, name) {
			continue
		}
		dest := filepath.Join(root, filepath.FromSlash(name))
		if !strings.HasPrefix(dest, root+string(filepath.Separator)) && dest != root {
			return fmt.Errorf("refusing to extract %q: it escapes the target", hdr.Name)
		}
		switch hdr.Typeflag {
		case tar.TypeDir:
			if err := os.MkdirAll(dest, 0o750); err != nil {
				return err
			}
			_ = os.Chmod(dest, fs.FileMode(hdr.Mode)&0o7777)
			dirTimes = append(dirTimes, struct {
				p string
				t time.Time
			}{dest, hdr.ModTime})
			out.Dirs++
		case tar.TypeSymlink:
			if err := os.MkdirAll(filepath.Dir(dest), 0o750); err != nil {
				return err
			}
			if _, err := os.Lstat(dest); err == nil {
				if !opts.Overwrite {
					return fmt.Errorf("%s already exists and overwrite was not confirmed", dest)
				}
				_ = os.Remove(dest)
			}
			if err := os.Symlink(hdr.Linkname, dest); err != nil {
				return err
			}
			out.Symlinks++
		case tar.TypeReg:
			if err := os.MkdirAll(filepath.Dir(dest), 0o750); err != nil {
				return err
			}
			if _, err := os.Lstat(dest); err == nil && !opts.Overwrite {
				return fmt.Errorf("%s already exists and overwrite was not confirmed", dest)
			}
			tmp := dest + fmt.Sprintf(".bv-partial-%d", time.Now().UnixNano())
			f, err := os.OpenFile(tmp, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
			if err != nil {
				return err
			}
			if _, err := io.Copy(f, tr); err != nil { //nolint:gosec // the stream is our own authenticated, size-checked archive
				_ = f.Close()
				_ = os.Remove(tmp)
				return err
			}
			if err := f.Close(); err != nil {
				_ = os.Remove(tmp)
				return err
			}
			_ = os.Chmod(tmp, fs.FileMode(hdr.Mode)&0o7777)
			_ = os.Lchown(tmp, hdr.Uid, hdr.Gid)
			_ = os.Chtimes(tmp, hdr.ModTime, hdr.ModTime)
			if err := os.Rename(tmp, dest); err != nil {
				_ = os.Remove(tmp)
				return err
			}
			out.Files++
		default:
			// Other entry types are never written by Backup.
		}
	}
	for i := len(dirTimes) - 1; i >= 0; i-- {
		_ = os.Chtimes(dirTimes[i].p, dirTimes[i].t, dirTimes[i].t)
	}
	return nil
}

// RemoveDeleted deletes paths a later incremental recorded as gone.
func RemoveDeleted(opts RestoreOptions, deleted []string) {
	root := filepath.Clean(opts.Target)
	for _, d := range deleted {
		if !wanted(opts.Paths, d) {
			continue
		}
		p := filepath.Join(root, filepath.FromSlash(d))
		if strings.HasPrefix(p, root+string(filepath.Separator)) {
			_ = os.RemoveAll(p)
		}
	}
}

// TargetIsEmpty reports whether dir holds nothing (a missing directory is empty).
func TargetIsEmpty(dir string) (bool, error) {
	entries, err := os.ReadDir(dir)
	if errors.Is(err, os.ErrNotExist) {
		return true, nil
	}
	return len(entries) == 0, err
}
