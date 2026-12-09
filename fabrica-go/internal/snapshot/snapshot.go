// Package snapshot tira uma foto dos arquivos do projeto e compara depois.
// Serve para os agentes externos: eles mexem no disco, o Fábrica descobre o que
// mudou, devolve o disco ao estado anterior e trata as mudanças como as do
// agente embutido (testes, revisão, aplicar com checkpoint, desfazer).
package snapshot

import (
	"bytes"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"sort"

	"fabrica/internal/workspace"
)

const (
	maxFile  = 2 << 20   // arquivos maiores ficam de fora
	maxTotal = 300 << 20 // projeto maior que isso não dá para fotografar
	maxFiles = 20000
)

// Snapshot guarda o conteúdo de cada arquivo (caminho absoluto).
type Snapshot struct {
	Root  string
	files map[string][]byte
	big   map[string]bool // grandes demais para guardar: não podem ser desfeitos
}

type Change struct {
	Path    string `json:"path"`
	Rel     string `json:"rel"`
	Content []byte `json:"-"` // nil quando apagado
	Deleted bool   `json:"deleted"`
	New     bool   `json:"new"`
}

func skip(d fs.DirEntry, path, root string) bool {
	return path != root && (workspace.SkipDirs[d.Name()] || d.Name() == ".git")
}

// Take fotografa o projeto.
func Take(root string) (*Snapshot, error) {
	s := &Snapshot{Root: root, files: map[string][]byte{}, big: map[string]bool{}}
	total := 0
	err := filepath.WalkDir(root, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		if d.IsDir() {
			if skip(d, p, root) {
				return filepath.SkipDir
			}
			return nil
		}
		if !d.Type().IsRegular() {
			return nil
		}
		info, err := d.Info()
		if err != nil {
			return nil
		}
		if info.Size() > maxFile {
			s.big[p] = true
			return nil
		}
		if len(s.files) >= maxFiles || total+int(info.Size()) > maxTotal {
			return errors.New("projeto grande demais para um agente externo (mais de 20 mil arquivos ou 300 MB fora de node_modules/.git)")
		}
		b, err := os.ReadFile(p)
		if err != nil {
			return nil
		}
		s.files[p] = b
		total += len(b)
		return nil
	})
	return s, err
}

// Changes compara o disco de agora com a foto.
func (s *Snapshot) Changes() []Change {
	var out []Change
	seen := map[string]bool{}
	_ = filepath.WalkDir(s.Root, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		if d.IsDir() {
			if skip(d, p, s.Root) {
				return filepath.SkipDir
			}
			return nil
		}
		if !d.Type().IsRegular() || s.big[p] {
			return nil
		}
		seen[p] = true
		info, err := d.Info()
		if err != nil || info.Size() > maxFile {
			return nil
		}
		b, err := os.ReadFile(p)
		if err != nil {
			return nil
		}
		old, had := s.files[p]
		if had && bytes.Equal(old, b) {
			return nil
		}
		out = append(out, Change{Path: p, Rel: rel(s.Root, p), Content: b, New: !had})
		return nil
	})
	for p := range s.files {
		if !seen[p] {
			out = append(out, Change{Path: p, Rel: rel(s.Root, p), Deleted: true})
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Rel < out[j].Rel })
	return out
}

// Before devolve o conteúdo do arquivo na hora da foto.
func (s *Snapshot) Before(path string) ([]byte, bool) {
	b, ok := s.files[path]
	return b, ok
}

// Restore devolve ao estado da foto os arquivos que mudaram.
func (s *Snapshot) Restore(changes []Change) error {
	var errs []error
	for _, c := range changes {
		if c.New {
			if err := os.Remove(c.Path); err != nil && !os.IsNotExist(err) {
				errs = append(errs, err)
			}
			removeEmptyDirs(filepath.Dir(c.Path), s.Root)
			continue
		}
		old := s.files[c.Path]
		if err := os.MkdirAll(filepath.Dir(c.Path), 0o755); err != nil {
			errs = append(errs, err)
			continue
		}
		if err := os.WriteFile(c.Path, old, 0o644); err != nil {
			errs = append(errs, err)
		}
	}
	return errors.Join(errs...)
}

// removeEmptyDirs apaga as pastas que o agente criou e ficaram vazias.
func removeEmptyDirs(dir, root string) {
	for dir != root && len(dir) > len(root) {
		if os.Remove(dir) != nil { // só apaga se estiver vazia
			return
		}
		dir = filepath.Dir(dir)
	}
}

func rel(root, p string) string {
	r, err := filepath.Rel(root, p)
	if err != nil {
		return p
	}
	return filepath.ToSlash(r)
}
