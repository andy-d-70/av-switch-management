// Install or update: the program's parts are copied to one fixed folder of the user; the data folder there is never
// touched. No Windows calls here, so that it is tested on any system.
package main

import (
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
)

// what belongs to the program and is replaced as a whole, so that nothing of an older version stays
var parts = []string{"python", "app", "AVSwitch.exe", "README.txt"}

// buildOf is the build stamp of the program in this folder, "" where there is none (an older version).
func buildOf(folder string) string {
	raw, _ := os.ReadFile(filepath.Join(folder, "app", "BUILD"))
	return strings.TrimSpace(string(raw))
}

// size is what install is going to copy.
func size(from string) (total int64) {
	for _, p := range parts {
		filepath.WalkDir(filepath.Join(from, p), func(_ string, d fs.DirEntry, err error) error {
			if err == nil && d.Type().IsRegular() {
				if info, err := d.Info(); err == nil {
					total += info.Size()
				}
			}
			return nil
		})
	}
	return total
}

// copies at once: a virus scanner looks at every new file, and it can look at several at the same time
const workers = 8

func copyFile(path, target string) (int64, error) {
	in, err := os.Open(path)
	if err != nil {
		return 0, err
	}
	defer in.Close()
	out, err := os.OpenFile(target, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o700)
	if err != nil {
		return 0, err
	}
	n, err := io.Copy(out, in)
	return n, errors.Join(err, out.Close())
}

// copyTree makes the folders first and then copies the files side by side. copied is only called from the caller's
// goroutine; after an error no further file is started.
func copyTree(from, to string, copied func(int64)) error {
	var files []string // relative to from
	err := filepath.WalkDir(from, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		rest, err := filepath.Rel(from, path)
		if err != nil {
			return err
		}
		if d.IsDir() {
			return os.MkdirAll(filepath.Join(to, rest), 0o700)
		}
		if !d.Type().IsRegular() {
			return fmt.Errorf("not a plain file: %s", path)
		}
		files = append(files, rest)
		return nil
	})
	if err != nil {
		return err
	}
	type result struct {
		n   int64
		err error
	}
	var (
		next    = make(chan string)
		results = make(chan result)
		failed  atomic.Bool
		running sync.WaitGroup
	)
	for range workers {
		running.Add(1)
		go func() {
			defer running.Done()
			for rest := range next {
				if failed.Load() {
					continue
				}
				n, err := copyFile(filepath.Join(from, rest), filepath.Join(to, rest))
				if err != nil {
					failed.Store(true)
				}
				results <- result{n, err}
			}
		}()
	}
	go func() {
		for _, rest := range files {
			next <- rest
		}
		close(next)
		running.Wait()
		close(results)
	}()
	var first error
	for r := range results {
		copied(r.n)
		if first == nil {
			first = r.err
		}
	}
	return first
}

// install copies the parts of "from" into "to". First everything is copied beside the old parts, then they are
// swapped; if that fails, the old version is put back. progress (may be nil) hears how much of it is copied.
func install(from, to string, progress func(done, total int64)) error {
	if err := os.MkdirAll(to, 0o700); err != nil {
		return err
	}
	total, bytes := size(from), int64(0)
	copied := func(n int64) {
		bytes += n
		if progress != nil {
			progress(bytes, total)
		}
	}
	for _, p := range parts {
		os.RemoveAll(filepath.Join(to, p+".new"))
		os.RemoveAll(filepath.Join(to, p+".old"))
		if err := copyTree(filepath.Join(from, p), filepath.Join(to, p+".new"), copied); err != nil {
			return err
		}
	}
	var done []string
	back := func() {
		for _, p := range done {
			os.RemoveAll(filepath.Join(to, p))
			os.Rename(filepath.Join(to, p+".old"), filepath.Join(to, p))
		}
	}
	for _, p := range parts {
		at := filepath.Join(to, p)
		if err := os.Rename(at, at+".old"); err != nil && !errors.Is(err, fs.ErrNotExist) {
			back()
			return err
		}
		done = append(done, p)
		if err := os.Rename(at+".new", at); err != nil {
			back()
			return err
		}
	}
	for _, p := range parts {
		os.RemoveAll(filepath.Join(to, p+".old"))
	}
	return nil
}
