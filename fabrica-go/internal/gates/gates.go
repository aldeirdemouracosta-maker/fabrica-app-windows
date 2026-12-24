// Package gates descobre e roda a compilação e os testes do projeto numa cópia
// temporária (com as edições pendentes aplicadas), sem tocar no projeto.
package gates

import (
	"bytes"
	"context"
	"fmt"
	"io"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"fabrica/internal/workspace"
)

type Gate struct {
	Name string
	Cmd  []string
}

type Result struct {
	Name    string  `json:"name"`
	Status  string  `json:"status"` // PASS | FAIL | ERROR
	Output  string  `json:"output"`
	Seconds float64 `json:"seconds"`
}

func (r Result) OK() bool { return r.Status == "PASS" }

func exists(root string, names ...string) bool {
	for _, n := range names {
		if _, err := os.Stat(filepath.Join(root, n)); err == nil {
			return true
		}
	}
	return false
}

// Python devolve o comando do Python que os testes usam (venv do projeto, se houver).
func Python(root string) []string { return python(root) }

func python(root string) []string {
	for _, venv := range []string{".venv", "venv"} {
		p := filepath.Join(root, venv, "bin", "python")
		if runtime.GOOS == "windows" {
			p = filepath.Join(root, venv, "Scripts", "python.exe")
		}
		if _, err := os.Stat(p); err == nil {
			return []string{p}
		}
	}
	if runtime.GOOS == "windows" {
		if _, err := exec.LookPath("py"); err == nil {
			return []string{"py", "-3"}
		}
	}
	for _, n := range []string{"python3", "python"} {
		if _, err := exec.LookPath(n); err == nil {
			return []string{n}
		}
	}
	return []string{"python"}
}

func hasPyFiles(root string) bool {
	found := false
	_ = filepath.WalkDir(root, func(p string, d fs.DirEntry, err error) error {
		if err != nil || found {
			return filepath.SkipAll
		}
		if d.IsDir() && p != root && workspace.SkipDirs[d.Name()] {
			return filepath.SkipDir
		}
		if !d.IsDir() && strings.HasSuffix(p, ".py") {
			found = true
		}
		return nil
	})
	return found
}

func hasPyTests(root string) bool {
	if exists(root, "tests", "test", "pytest.ini", "conftest.py") {
		return true
	}
	m, _ := filepath.Glob(filepath.Join(root, "test_*.py"))
	return len(m) > 0
}

// Detect escolhe os gates pelo tipo de projeto.
func Detect(root string) []Gate {
	return detect(root, root)
}

// Keep the original interpreter, but include tests staged in the temporary copy.
func detect(root, staged string) []Gate {
	var gs []Gate
	if exists(root, "go.mod") {
		gs = append(gs, Gate{"go build", []string{"go", "build", "./..."}}, Gate{"go test", []string{"go", "test", "./..."}})
	}
	if exists(root, "Cargo.toml") {
		gs = append(gs, Gate{"cargo test", []string{"cargo", "test", "--quiet"}})
	}
	if exists(root, "package.json") {
		b, _ := os.ReadFile(filepath.Join(root, "package.json"))
		if bytes.Contains(b, []byte(`"test"`)) {
			npm := "npm"
			if runtime.GOOS == "windows" {
				npm = "npm.cmd"
			}
			gs = append(gs, Gate{"npm test", []string{npm, "test", "--silent"}})
		}
	}
	if hasPyFiles(staged) {
		py := python(root)
		gs = append(gs, Gate{"python compile", append(append([]string{}, py...), "-m", "compileall", "-q", ".")})
		if hasPyTests(staged) {
			gs = append(gs, Gate{"pytest", append(append([]string{}, py...), "-m", "pytest", "-q", "-x", "--no-header", "-p", "no:cacheprovider")})
		}
	}
	return gs
}

// Pending é uma edição ainda não aplicada (caminho relativo ao projeto).
type Pending struct {
	Rel     string
	Content string
	Delete  bool // o arquivo foi apagado
}

// Run copia o projeto para uma pasta temporária, aplica as edições e roda os gates.
func Run(ctx context.Context, root string, pending []Pending, timeout time.Duration, progress func(string)) ([]Result, error) {
	gs := Detect(root)
	if len(gs) == 0 && len(pending) == 0 {
		return nil, nil
	}
	tmp, err := os.MkdirTemp("", "fabrica-gates-")
	if err != nil {
		return nil, err
	}
	defer os.RemoveAll(tmp)
	if err := copyTree(root, tmp); err != nil {
		return nil, fmt.Errorf("não consegui copiar o projeto para testar: %w", err)
	}
	for _, p := range pending {
		dst := filepath.Join(tmp, filepath.FromSlash(p.Rel))
		if !filepath.IsLocal(p.Rel) {
			return nil, fmt.Errorf("caminho inválido: %s", p.Rel)
		}
		if p.Delete {
			_ = os.Remove(dst)
			continue
		}
		_ = os.MkdirAll(filepath.Dir(dst), 0o755)
		if err := os.WriteFile(dst, []byte(p.Content), 0o644); err != nil {
			return nil, err
		}
	}
	var out []Result
	if len(pending) > 0 {
		gs = detect(root, tmp)
	}
	for _, g := range gs {
		if progress != nil {
			progress(g.Name)
		}
		out = append(out, runOne(ctx, tmp, g, timeout))
		if ctx.Err() != nil {
			break
		}
	}
	return out, nil
}

func runOne(ctx context.Context, dir string, g Gate, timeout time.Duration) Result {
	start := time.Now()
	cctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	cmd := exec.CommandContext(cctx, g.Cmd[0], g.Cmd[1:]...)
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "PYTHONDONTWRITEBYTECODE=1", "CI=1", "PYTHONIOENCODING=utf-8")
	// testes de tela sem abrir janelas: pygame e Qt em modo "sem tela"
	for _, kv := range []string{"SDL_VIDEODRIVER=dummy", "SDL_AUDIODRIVER=dummy", "QT_QPA_PLATFORM=offscreen"} {
		if k, _, _ := strings.Cut(kv, "="); os.Getenv(k) == "" {
			cmd.Env = append(cmd.Env, kv)
		}
	}
	hideWindow(cmd)
	var buf bytes.Buffer
	cmd.Stdout, cmd.Stderr = &buf, &buf
	err := cmd.Run()
	r := Result{Name: g.Name, Seconds: time.Since(start).Seconds(), Output: tail(buf.String(), 6000)}
	switch {
	case err == nil:
		r.Status = "PASS"
	case cctx.Err() == context.DeadlineExceeded:
		r.Status, r.Output = "ERROR", r.Output+fmt.Sprintf("\n[tempo esgotado: %s]", timeout)
	case isNotFound(err):
		r.Status, r.Output = "ERROR", fmt.Sprintf("comando não encontrado: %s (instale ou ajuste o PATH)", g.Cmd[0])
	default:
		r.Status = "FAIL"
	}
	return r
}

func isNotFound(err error) bool {
	var ee *exec.Error
	return err != nil && (strings.Contains(err.Error(), "executable file not found") || errorsAs(err, &ee))
}

func tail(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return "[…]\n" + s[len(s)-n:]
}

func copyTree(src, dst string) error {
	return filepath.WalkDir(src, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		rel, _ := filepath.Rel(src, p)
		if d.IsDir() {
			if p != src && workspace.SkipDirs[d.Name()] {
				return filepath.SkipDir
			}
			return os.MkdirAll(filepath.Join(dst, rel), 0o755)
		}
		if !d.Type().IsRegular() {
			return nil
		}
		in, err := os.Open(p)
		if err != nil {
			return nil
		}
		defer in.Close()
		out, err := os.Create(filepath.Join(dst, rel))
		if err != nil {
			return err
		}
		_, err = io.Copy(out, in)
		out.Close()
		return err
	})
}

// Summary é o texto curto que vai para o modelo e para a tela.
func Summary(rs []Result) string {
	if len(rs) == 0 {
		return "Nenhum teste ou compilação detectado neste projeto."
	}
	var sb strings.Builder
	for _, r := range rs {
		fmt.Fprintf(&sb, "- %s: %s\n", r.Name, r.Status)
	}
	for _, r := range rs {
		if !r.OK() {
			fmt.Fprintf(&sb, "\n--- saída de %s (final) ---\n%s\n", r.Name, tail(r.Output, 3000))
		}
	}
	return sb.String()
}

func AllOK(rs []Result) bool {
	for _, r := range rs {
		if !r.OK() {
			return false
		}
	}
	return true
}
