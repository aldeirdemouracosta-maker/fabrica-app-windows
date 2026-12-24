package mcpx

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestInlineFiles(t *testing.T) {
	dir := t.TempDir()
	os.MkdirAll(filepath.Join(dir, ".playwright-mcp"), 0o755)
	os.WriteFile(filepath.Join(dir, ".playwright-mcp", "page.yml"), []byte(`- heading "Entrou!" [ref=e2]`), 0o644)
	out := inlineFiles("### Snapshot\n- [Snapshot](.playwright-mcp/page.yml)", dir)
	if !strings.Contains(out, `heading "Entrou!"`) || strings.Contains(out, "](") {
		t.Fatalf("não incluiu o arquivo:\n%s", out)
	}
	if got := inlineFiles("- [Snapshot](sumiu.yml)", dir); got != "- [Snapshot](sumiu.yml)" {
		t.Fatalf("link de arquivo inexistente deve ficar como está: %s", got)
	}
}
