package gates

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// The first test in a Python project can be part of the proposed changes.
func TestFirstPendingPytest(t *testing.T) {
	root := t.TempDir()
	if err := os.WriteFile(filepath.Join(root, "app.py"), []byte("value=1\n"), 0644); err != nil {
		t.Fatal(err)
	}
	changes := []Pending{{Rel: "tests/test_first.py", Content: "def test_first():\n    assert False, 'expected failure'\n"}}
	results, err := Run(context.Background(), root, changes, 30*time.Second, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(results) != 2 || results[1].Name != "pytest" || AllOK(results) {
		t.Fatalf("pending test skipped or accepted: %+v", results)
	}
	if os.Getenv("FABRICA_REQUIRE_PYTEST") == "1" && (results[1].Status != "FAIL" || !strings.Contains(results[1].Output, "expected failure")) {
		t.Fatalf("expected assertion failure: %+v", results[1])
	}
	if _, err := os.Stat(filepath.Join(root, "tests")); !os.IsNotExist(err) {
		t.Fatal("original project changed")
	}
}

func TestPendingOutsideProject(t *testing.T) {
	if _, err := Run(context.Background(), t.TempDir(), []Pending{{Rel: "../outside.txt"}}, time.Second, nil); err == nil {
		t.Fatal("expected path rejection")
	}
}
