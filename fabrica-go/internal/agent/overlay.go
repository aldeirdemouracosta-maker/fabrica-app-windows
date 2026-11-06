package agent

import (
	"errors"
	"fmt"
	"os"
	"sort"
	"strings"
	"sync"

	"fabrica/internal/workspace"
)

// Overlay guarda as edições do agente em memória até serem aplicadas.
type Overlay struct {
	WS *workspace.Workspace

	mu      sync.Mutex
	edits   map[string]string // caminho absoluto -> conteúdo novo
	orig    map[string]*string
	readSet map[string]bool
}

func NewOverlay(ws *workspace.Workspace) *Overlay {
	return &Overlay{WS: ws, edits: map[string]string{}, orig: map[string]*string{}, readSet: map[string]bool{}}
}

const maxFileBytes = 1 << 20

// Read devolve o conteúdo atual (com edições) e marca o arquivo como lido.
func (o *Overlay) Read(abs string) (string, error) {
	o.mu.Lock()
	defer o.mu.Unlock()
	o.readSet[abs] = true
	if c, ok := o.edits[abs]; ok {
		return c, nil
	}
	return o.disk(abs)
}

func (o *Overlay) disk(abs string) (string, error) {
	st, err := os.Stat(abs)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return "", fmt.Errorf("arquivo não existe: %s", o.WS.Rel(abs))
		}
		return "", err
	}
	if st.IsDir() {
		return "", fmt.Errorf("%s é uma pasta; use list_files", o.WS.Rel(abs))
	}
	if st.Size() > maxFileBytes {
		return "", fmt.Errorf("arquivo grande demais (%d KB)", st.Size()/1024)
	}
	b, err := os.ReadFile(abs)
	if err != nil {
		return "", err
	}
	if strings.IndexByte(string(b[:min(len(b), 8000)]), 0) >= 0 {
		return "", fmt.Errorf("%s é binário", o.WS.Rel(abs))
	}
	return string(b), nil
}

func (o *Overlay) WasRead(abs string) bool {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.readSet[abs]
}

func (o *Overlay) Exists(abs string) bool {
	o.mu.Lock()
	_, ok := o.edits[abs]
	o.mu.Unlock()
	if ok {
		return true
	}
	_, err := os.Stat(abs)
	return err == nil
}

// Write grava em memória o conteúdo novo.
func (o *Overlay) Write(abs, content string) {
	o.mu.Lock()
	defer o.mu.Unlock()
	if _, ok := o.orig[abs]; !ok {
		if b, err := os.ReadFile(abs); err == nil {
			s := string(b)
			o.orig[abs] = &s
		} else {
			o.orig[abs] = nil
		}
	}
	o.edits[abs] = content
	o.readSet[abs] = true
}

// Change é uma alteração pronta para aplicar.
type Change struct {
	Path    string  `json:"path"` // absoluto
	Rel     string  `json:"rel"`
	Old     *string `json:"-"`
	Content string  `json:"-"`
	Deleted bool    `json:"deleted,omitempty"` // apagado (só agentes externos apagam)
}

func (o *Overlay) Changes() []Change {
	o.mu.Lock()
	defer o.mu.Unlock()
	var out []Change
	for p, c := range o.edits {
		old := o.orig[p]
		if old != nil && *old == c {
			continue
		}
		out = append(out, Change{Path: p, Rel: o.WS.Rel(p), Old: old, Content: c})
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Rel < out[j].Rel })
	return out
}

func (o *Overlay) Diff() string {
	var sb strings.Builder
	for _, c := range o.Changes() {
		old := ""
		if c.Old != nil {
			old = *c.Old
		}
		sb.WriteString(UnifiedDiff(c.Rel, old, c.Content))
	}
	return sb.String()
}
