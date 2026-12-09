// Package workspace define onde a IA pode ler e escrever: a pasta do projeto e
// as pastas extras que você permitiu (uma vez por pasta).
package workspace

import (
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strings"
	"sync"
)

// Pastas que nunca entram em listagens, buscas nem cópias para os testes.
var SkipDirs = map[string]bool{
	".git": true, "node_modules": true, ".venv": true, "venv": true, "__pycache__": true,
	".fabrica": true, "dist": true, "build": true, "target": true, ".idea": true,
	".vs": true, "bin": true, "obj": true, ".pytest_cache": true, ".mypy_cache": true,
}

// OutsideError: o caminho está fora do projeto e das pastas permitidas.
// Dir é a pasta que precisa de permissão.
type OutsideError struct{ Path, Dir string }

func (e *OutsideError) Error() string {
	return fmt.Sprintf("a pasta %s está fora do projeto e ainda não foi permitida", e.Dir)
}

// Asker pergunta ao usuário se a IA pode usar uma pasta fora do projeto.
type Asker func(dir string) bool

type Workspace struct {
	Root string

	mu      sync.Mutex
	allowed []string
	denied  map[string]bool
	ask     Asker
	onAllow func(dir string)
}

func New(root string, allowed []string, ask Asker, onAllow func(string)) (*Workspace, error) {
	abs, err := filepath.Abs(root)
	if err != nil {
		return nil, err
	}
	st, err := os.Stat(abs)
	if err != nil || !st.IsDir() {
		return nil, fmt.Errorf("pasta de projeto inválida: %s", root)
	}
	w := &Workspace{Root: filepath.Clean(abs), ask: ask, onAllow: onAllow, denied: map[string]bool{}}
	for _, d := range allowed {
		if d = strings.TrimSpace(d); d != "" {
			w.allowed = append(w.allowed, filepath.Clean(d))
		}
	}
	return w, nil
}

func (w *Workspace) Allowed() []string {
	w.mu.Lock()
	defer w.mu.Unlock()
	return append([]string(nil), w.allowed...)
}

func samePath(a, b string) bool {
	if runtime.GOOS == "windows" {
		return strings.EqualFold(a, b)
	}
	return a == b
}

func within(path, dir string) bool {
	rel, err := filepath.Rel(dir, path)
	if err != nil {
		return false
	}
	if runtime.GOOS == "windows" && !samePath(filepath.VolumeName(path), filepath.VolumeName(dir)) {
		return false
	}
	return rel == "." || (!strings.HasPrefix(rel, "..") && !filepath.IsAbs(rel))
}

// Resolve transforma um caminho do modelo (relativo ao projeto ou absoluto) em
// absoluto. Fora do projeto, pergunta uma vez ao usuário pela pasta de topo.
func (w *Workspace) Resolve(p string) (string, error) { return w.resolve(p, true) }

func (w *Workspace) resolve(p string, mayAsk bool) (string, error) {
	p = strings.TrimSpace(p)
	if p == "" || p == "." {
		return w.Root, nil
	}
	// O modelo às vezes manda "C:/Projetos/x" ou "/c/Projetos" com barras trocadas.
	p = filepath.FromSlash(p)
	var abs string
	if filepath.IsAbs(p) {
		abs = filepath.Clean(p)
	} else {
		abs = filepath.Clean(filepath.Join(w.Root, p))
	}
	if within(abs, w.Root) {
		return abs, nil
	}
	w.mu.Lock()
	for _, d := range w.allowed {
		if within(abs, d) {
			w.mu.Unlock()
			return abs, nil
		}
	}
	dir := topDir(abs)
	denied := w.denied[strings.ToLower(dir)]
	w.mu.Unlock()
	if denied || w.ask == nil || !mayAsk {
		return "", &OutsideError{Path: abs, Dir: dir}
	}
	if !w.ask(dir) {
		w.mu.Lock()
		w.denied[strings.ToLower(dir)] = true
		w.mu.Unlock()
		return "", &OutsideError{Path: abs, Dir: dir}
	}
	w.mu.Lock()
	w.allowed = append(w.allowed, dir)
	w.mu.Unlock()
	if w.onAllow != nil {
		w.onAllow(dir)
	}
	return abs, nil
}

// ResolveNoAsk resolve sem perguntar: só projeto e pastas já permitidas.
func (w *Workspace) ResolveNoAsk(p string) (string, error) { return w.resolve(p, false) }

// topDir: a pasta a permitir. Para um arquivo, a pasta dele; nunca a raiz do disco.
func topDir(abs string) string {
	dir := abs
	if st, err := os.Stat(abs); err != nil || !st.IsDir() {
		dir = filepath.Dir(abs)
	}
	if dir == filepath.VolumeName(dir)+string(filepath.Separator) || dir == "/" {
		return abs
	}
	return dir
}

// Rel mostra o caminho de forma curta para o modelo e para a tela.
func (w *Workspace) Rel(abs string) string {
	if within(abs, w.Root) {
		r, _ := filepath.Rel(w.Root, abs)
		return filepath.ToSlash(r)
	}
	return abs
}

// ListFiles lista arquivos (até limit) a partir de dir, pulando SkipDirs.
func (w *Workspace) ListFiles(dir string, limit int) ([]string, bool) {
	var out []string
	truncated := false
	_ = filepath.WalkDir(dir, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		if d.IsDir() {
			if path != dir && (SkipDirs[d.Name()] || strings.HasPrefix(d.Name(), ".")) {
				return filepath.SkipDir
			}
			return nil
		}
		if len(out) >= limit {
			truncated = true
			return errors.New("limite")
		}
		out = append(out, w.Rel(path))
		return nil
	})
	sort.Strings(out)
	return out, truncated
}
