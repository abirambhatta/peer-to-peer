// Package saves packs a game's save files into a zip, unpacks them safely, and
// fingerprints them so unchanged worlds are never re-uploaded.
package saves

import (
	"archive/zip"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

// ErrNoSave means none of the save entries exist yet (e.g. a brand-new world).
var ErrNoSave = errors.New("no save files found")

type file struct {
	rel  string // slash path relative to root
	abs  string
	size int64
	mod  time.Time
}

func excluded(rel string, exclude []string) bool {
	for _, pat := range exclude {
		if ok, _ := path.Match(pat, rel); ok {
			return true
		}
		if ok, _ := path.Match(pat, path.Base(rel)); ok {
			return true
		}
	}
	return false
}

// listFiles walks every included entry. Missing entries are skipped.
func listFiles(root string, include, exclude []string) ([]file, error) {
	var out []file
	seen := map[string]bool{}
	for _, inc := range include {
		start := filepath.Join(root, filepath.FromSlash(inc))
		info, err := os.Stat(start)
		if os.IsNotExist(err) {
			continue
		}
		if err != nil {
			return nil, err
		}
		if !info.IsDir() {
			rel := path.Clean(inc)
			if !seen[rel] && !excluded(rel, exclude) {
				seen[rel] = true
				out = append(out, file{rel, start, info.Size(), info.ModTime()})
			}
			continue
		}
		err = filepath.WalkDir(start, func(p string, d fs.DirEntry, err error) error {
			if err != nil {
				return err
			}
			if d.IsDir() {
				return nil
			}
			r, err := filepath.Rel(root, p)
			if err != nil {
				return err
			}
			rel := filepath.ToSlash(r)
			if seen[rel] || excluded(rel, exclude) {
				return nil
			}
			fi, err := d.Info()
			if err != nil {
				return err
			}
			seen[rel] = true
			out = append(out, file{rel, p, fi.Size(), fi.ModTime()})
			return nil
		})
		if err != nil {
			return nil, err
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].rel < out[j].rel })
	return out, nil
}

// TreeHash fingerprints the save by file paths and contents (not timestamps).
// It returns "" if there is no save.
func TreeHash(root string, include, exclude []string) (string, error) {
	files, err := listFiles(root, include, exclude)
	if err != nil {
		return "", err
	}
	if len(files) == 0 {
		return "", nil
	}
	h := sha256.New()
	for _, f := range files {
		fh, err := hashFile(f.abs)
		if err != nil {
			return "", err
		}
		fmt.Fprintf(h, "%s\x00%d\x00%s\n", f.rel, f.size, fh)
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

func hashFile(p string) (string, error) {
	f, err := os.Open(p)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

// Info describes a packed save.
type Info struct {
	SHA256   string `json:"sha256"`    // of the zip file
	TreeHash string `json:"tree_hash"` // of the save contents
	Size     int64  `json:"size"`
	Files    int    `json:"files"`
}

// Pack zips the save into dst.
func Pack(root string, include, exclude []string, dst string) (Info, error) {
	files, err := listFiles(root, include, exclude)
	if err != nil {
		return Info{}, err
	}
	if len(files) == 0 {
		return Info{}, fmt.Errorf("%w in %s (looked for: %s)", ErrNoSave, root, strings.Join(include, ", "))
	}
	if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
		return Info{}, err
	}
	out, err := os.Create(dst)
	if err != nil {
		return Info{}, err
	}
	zw := zip.NewWriter(out)
	tree := sha256.New()
	for _, f := range files {
		hdr := &zip.FileHeader{Name: f.rel, Method: zip.Deflate, Modified: f.mod}
		w, err := zw.CreateHeader(hdr)
		if err != nil {
			out.Close()
			return Info{}, err
		}
		in, err := os.Open(f.abs)
		if err != nil {
			out.Close()
			return Info{}, fmt.Errorf("cannot read %s (is the game still running?): %w", f.rel, err)
		}
		fh := sha256.New()
		n, err := io.Copy(io.MultiWriter(w, fh), in)
		in.Close()
		if err != nil {
			out.Close()
			return Info{}, err
		}
		fmt.Fprintf(tree, "%s\x00%d\x00%s\n", f.rel, n, hex.EncodeToString(fh.Sum(nil)))
	}
	if err := zw.Close(); err != nil {
		out.Close()
		return Info{}, err
	}
	if err := out.Close(); err != nil {
		return Info{}, err
	}
	zsha, err := hashFile(dst)
	if err != nil {
		return Info{}, err
	}
	st, _ := os.Stat(dst)
	return Info{SHA256: zsha, TreeHash: hex.EncodeToString(tree.Sum(nil)), Size: st.Size(), Files: len(files)}, nil
}

// topLevel returns the include entry a zip path belongs to, or "".
func topLevel(rel string, include []string) string {
	for _, inc := range include {
		inc = path.Clean(inc)
		if rel == inc || strings.HasPrefix(rel, inc+"/") {
			return inc
		}
	}
	return ""
}

// Restore replaces the local save with the zip's contents. Every existing
// included entry is first MOVED into backupDir, so nothing local is ever lost.
func Restore(zipPath, root string, include []string, backupDir string) (backedUp int, err error) {
	zr, err := zip.OpenReader(zipPath)
	if err != nil {
		return 0, err
	}
	defer zr.Close()
	// Validate every path before touching the disk.
	for _, f := range zr.File {
		rel := path.Clean(f.Name)
		if path.IsAbs(rel) || strings.HasPrefix(rel, "../") || rel == ".." || strings.Contains(f.Name, "\\") {
			return 0, fmt.Errorf("unsafe path in archive: %q", f.Name)
		}
		if topLevel(rel, include) == "" {
			return 0, fmt.Errorf("archive entry %q is not one of this game's save entries", f.Name)
		}
	}
	if err := os.MkdirAll(root, 0o755); err != nil {
		return 0, err
	}
	for _, inc := range include {
		src := filepath.Join(root, filepath.FromSlash(inc))
		if _, err := os.Stat(src); os.IsNotExist(err) {
			continue
		}
		dst := filepath.Join(backupDir, filepath.FromSlash(inc))
		if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
			return backedUp, err
		}
		if err := move(src, dst); err != nil {
			return backedUp, fmt.Errorf("could not back up %s before replacing it (is the game running?): %w", inc, err)
		}
		backedUp++
	}
	for _, f := range zr.File {
		if f.FileInfo().IsDir() {
			continue
		}
		dst := filepath.Join(root, filepath.FromSlash(path.Clean(f.Name)))
		if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
			return backedUp, err
		}
		in, err := f.Open()
		if err != nil {
			return backedUp, err
		}
		out, err := os.Create(dst)
		if err != nil {
			in.Close()
			return backedUp, err
		}
		_, err = io.Copy(out, in)
		in.Close()
		if cerr := out.Close(); err == nil {
			err = cerr
		}
		if err != nil {
			return backedUp, err
		}
		if !f.Modified.IsZero() {
			_ = os.Chtimes(dst, f.Modified, f.Modified)
		}
	}
	return backedUp, nil
}

// Fingerprint is a cheap size+mtime signature used to detect when a game has
// finished writing its save.
func Fingerprint(root string, include, exclude []string) (string, error) {
	files, err := listFiles(root, include, exclude)
	if err != nil {
		return "", err
	}
	var b strings.Builder
	for _, f := range files {
		fmt.Fprintf(&b, "%s|%d|%d\n", f.rel, f.size, f.mod.UnixNano())
	}
	return b.String(), nil
}

// WaitQuiet blocks until the save has not changed for `quiet`, or `timeout` passes.
func WaitQuiet(root string, include, exclude []string, quiet, poll, timeout time.Duration) error {
	deadline := time.Now().Add(timeout)
	last, err := Fingerprint(root, include, exclude)
	if err != nil {
		return err
	}
	stableSince := time.Now()
	for {
		if time.Since(stableSince) >= quiet {
			return nil
		}
		if time.Now().After(deadline) {
			return fmt.Errorf("save files kept changing for %s", timeout)
		}
		time.Sleep(poll)
		cur, err := Fingerprint(root, include, exclude)
		if err != nil {
			return err
		}
		if cur != last {
			last, stableSince = cur, time.Now()
		}
	}
}

// move renames src to dst, falling back to copy+delete when they are on
// different drives (e.g. game on D:, backups on C:).
func move(src, dst string) error {
	if err := os.Rename(src, dst); err == nil {
		return nil
	}
	if err := copyTree(src, dst); err != nil {
		return err
	}
	return os.RemoveAll(src)
}

func copyTree(src, dst string) error {
	return filepath.WalkDir(src, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		rel, err := filepath.Rel(src, p)
		if err != nil {
			return err
		}
		target := filepath.Join(dst, rel)
		if d.IsDir() {
			return os.MkdirAll(target, 0o755)
		}
		if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
			return err
		}
		in, err := os.Open(p)
		if err != nil {
			return err
		}
		defer in.Close()
		out, err := os.Create(target)
		if err != nil {
			return err
		}
		if _, err := io.Copy(out, in); err != nil {
			out.Close()
			return err
		}
		return out.Close()
	})
}
