package main

import (
	"fmt"
	"os"
	"path/filepath"
	"testing"
)

func put(t *testing.T, root, name, text string) {
	t.Helper()
	path := filepath.Join(root, name)
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(text), 0o600); err != nil {
		t.Fatal(err)
	}
}

func read(root, name string) string {
	raw, _ := os.ReadFile(filepath.Join(root, name))
	return string(raw)
}

func release(t *testing.T, version string) string {
	root := t.TempDir()
	put(t, root, "python/python.exe", version)
	put(t, root, "app/switch_overview/web.py", version)
	put(t, root, "AVSwitch.exe", version)
	put(t, root, "README.txt", version)
	return root
}

func TestUpdateReplacesTheProgramAndKeepsTheData(t *testing.T) {
	to := filepath.Join(t.TempDir(), "AVSwitch")
	first := release(t, "one")
	put(t, first, "app/only_in_the_old_version.py", "x")
	if err := install(first, to, nil); err != nil {
		t.Fatal(err)
	}
	put(t, to, "data/data.db", "mine")
	if err := install(release(t, "two"), to, nil); err != nil {
		t.Fatal(err)
	}
	for name, want := range map[string]string{"AVSwitch.exe": "two", "app/switch_overview/web.py": "two", "data/data.db": "mine",
		"app/only_in_the_old_version.py": ""} {
		if got := read(to, name); got != want {
			t.Errorf("%s: %q, want %q", name, got, want)
		}
	}
	if left, _ := filepath.Glob(filepath.Join(to, "*.old")); len(left) > 0 {
		t.Errorf("left over: %v", left)
	}
}

func TestABrokenDownloadLeavesTheInstalledVersion(t *testing.T) {
	to := filepath.Join(t.TempDir(), "AVSwitch")
	if err := install(release(t, "one"), to, nil); err != nil {
		t.Fatal(err)
	}
	broken := release(t, "two")
	os.RemoveAll(filepath.Join(broken, "app"))
	if install(broken, to, nil) == nil {
		t.Fatal("no error")
	}
	if got := read(to, "python/python.exe"); got != "one" {
		t.Errorf("python: %q", got)
	}
}

func TestProgressReachesTheWholeSize(t *testing.T) {
	from := release(t, "one")
	var last, total int64
	if err := install(from, filepath.Join(t.TempDir(), "AVSwitch"), func(done, all int64) { last, total = done, all }); err != nil {
		t.Fatal(err)
	}
	if total != 12 || last != total {
		t.Errorf("copied %d of %d", last, total)
	}
}

func TestBuildStamp(t *testing.T) {
	root := release(t, "one")
	if got := buildOf(root); got != "" {
		t.Errorf("no stamp: %q", got)
	}
	put(t, root, "app/BUILD", "1.0 abc\n")
	if got := buildOf(root); got != "1.0 abc" {
		t.Errorf("stamp: %q", got)
	}
}

func TestLanguage(t *testing.T) {
	root := t.TempDir()
	put(t, root, "data/x", "")
	if got := language(root); got != "en" {
		t.Errorf("default: %q", got)
	}
	chooseLanguage(root, "de")
	home = root
	if got := tr("Quit"); got != "Beenden" {
		t.Errorf("german: %q", got)
	}
	chooseLanguage(root, "en")
	if got := tr("Quit"); got != "Quit" {
		t.Errorf("english: %q", got)
	}
}

// many more files than there are workers: each one arrives whole, and the progress adds up
func TestManyFilesAreCopiedSideBySide(t *testing.T) {
	from, to := t.TempDir(), t.TempDir()
	var want int64
	for i := range 300 {
		path := filepath.Join(from, fmt.Sprintf("d%d", i%7), fmt.Sprintf("f%d", i))
		os.MkdirAll(filepath.Dir(path), 0o700)
		data := []byte(fmt.Sprintf("file %d", i))
		want += int64(len(data))
		if err := os.WriteFile(path, data, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	var got int64
	if err := copyTree(from, to, func(n int64) { got += n }); err != nil {
		t.Fatal(err)
	}
	for i := range 300 {
		raw, err := os.ReadFile(filepath.Join(to, fmt.Sprintf("d%d", i%7), fmt.Sprintf("f%d", i)))
		if err != nil || string(raw) != fmt.Sprintf("file %d", i) {
			t.Fatalf("file %d: %q %v", i, raw, err)
		}
	}
	if got != want {
		t.Fatalf("progress %d of %d", got, want)
	}
}
