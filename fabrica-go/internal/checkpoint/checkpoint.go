// Package checkpoint aplica as mudanças guardando antes uma cópia do que existia,
// para que "desfazer" volte exatamente ao estado anterior.
package checkpoint

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"time"
)

type File struct {
	Path    string `json:"path"`
	Existed bool   `json:"existed"`
	Backup  string `json:"backup,omitempty"`
}

type Manifest struct {
	ID      string    `json:"id"`
	Created time.Time `json:"created"`
	Label   string    `json:"label"`
	Files   []File    `json:"files"`
}

type Edit struct {
	Path    string // absoluto
	Content string
	Delete  bool `json:",omitempty"` // apagar o arquivo
}

type Store struct{ dir string }

func NewStore(dataDir string) *Store { return &Store{dir: filepath.Join(dataDir, "checkpoints")} }

// Apply grava as edições e devolve o id do checkpoint. Em caso de falha no meio,
// desfaz o que já tinha gravado.
func (s *Store) Apply(label string, edits []Edit) (string, error) {
	id := time.Now().Format("20060102-150405.000000")
	base := filepath.Join(s.dir, id)
	if err := os.MkdirAll(base, 0o755); err != nil {
		return "", err
	}
	m := Manifest{ID: id, Created: time.Now(), Label: label}
	for i, e := range edits {
		f := File{Path: e.Path}
		if b, err := os.ReadFile(e.Path); err == nil {
			f.Existed = true
			f.Backup = fmt.Sprintf("%04d.bak", i)
			if err := os.WriteFile(filepath.Join(base, f.Backup), b, 0o644); err != nil {
				return "", err
			}
		}
		m.Files = append(m.Files, f)
	}
	if err := writeManifest(base, m); err != nil {
		return "", err
	}
	for i, e := range edits {
		if e.Delete {
			if err := os.Remove(e.Path); err != nil && !os.IsNotExist(err) {
				partial := m
				partial.Files = m.Files[:i+1]
				_ = restore(base, partial)
				return "", fmt.Errorf("falha ao apagar %s: %w", e.Path, err)
			}
			continue
		}
		err := os.MkdirAll(filepath.Dir(e.Path), 0o755)
		if err == nil {
			err = os.WriteFile(e.Path, []byte(e.Content), 0o644)
		}
		if err != nil {
			partial := m
			partial.Files = m.Files[:i+1]
			_ = restore(base, partial)
			return "", fmt.Errorf("falha ao gravar %s: %w", e.Path, err)
		}
	}
	return id, nil
}

func writeManifest(base string, m Manifest) error {
	b, err := json.MarshalIndent(m, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(filepath.Join(base, "manifest.json"), b, 0o644)
}

// Rollback volta os arquivos do checkpoint ao estado anterior.
func (s *Store) Rollback(id string) error {
	base := filepath.Join(s.dir, id)
	b, err := os.ReadFile(filepath.Join(base, "manifest.json"))
	if err != nil {
		return fmt.Errorf("checkpoint %s não encontrado", id)
	}
	var m Manifest
	if err := json.Unmarshal(b, &m); err != nil {
		return err
	}
	return restore(base, m)
}

func restore(base string, m Manifest) error {
	for _, f := range m.Files {
		if !f.Existed {
			if err := os.Remove(f.Path); err != nil && !os.IsNotExist(err) {
				return err
			}
			continue
		}
		b, err := os.ReadFile(filepath.Join(base, f.Backup))
		if err != nil {
			return err
		}
		if err := os.WriteFile(f.Path, b, 0o644); err != nil {
			return err
		}
	}
	return nil
}
