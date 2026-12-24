// Package convo guarda as conversas de cada projeto. Um projeto pode ter
// várias: cada uma tem seu próprio histórico de chat e suas próprias tarefas
// na tela, para você separar "esse recurso" de "aquele outro" sem misturar o
// contexto que vai para a IA.
package convo

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"sync"
	"time"
)

type Conversation struct {
	ID      string    `json:"id"`
	Project string    `json:"project"`
	Title   string    `json:"title"`
	Created time.Time `json:"created"`
	Updated time.Time `json:"updated"`
}

type file struct {
	Conversations []Conversation    `json:"conversations"`
	Active        map[string]string `json:"active"` // project -> id da conversa atual
}

type Store struct {
	mu   sync.Mutex
	path string
	f    file
	seq  int
}

func Open(dataDir string) *Store {
	s := &Store{path: filepath.Join(dataDir, "conversas.json"), f: file{Active: map[string]string{}}}
	if b, err := os.ReadFile(s.path); err == nil {
		_ = json.Unmarshal(b, &s.f)
	}
	if s.f.Active == nil {
		s.f.Active = map[string]string{}
	}
	return s
}

func (s *Store) save() {
	b, err := json.MarshalIndent(s.f, "", "  ")
	if err != nil {
		return
	}
	_ = os.MkdirAll(filepath.Dir(s.path), 0o755)
	_ = os.WriteFile(s.path, b, 0o644)
}

func (s *Store) newID() string {
	s.seq++
	return fmt.Sprintf("%d-%d", time.Now().UnixNano(), s.seq)
}

// Ensure devolve a conversa ativa do projeto, criando a primeira ("Conversa 1")
// se ele ainda não tiver nenhuma. É sempre seguro chamar, mesmo em projeto novo.
func (s *Store) Ensure(project string) Conversation {
	s.mu.Lock()
	defer s.mu.Unlock()
	if id := s.f.Active[project]; id != "" {
		if c, ok := s.find(id); ok {
			return c
		}
	}
	// projeto sem conversa ativa: usa a mais antiga dele, se houver, ou cria
	var oldest *Conversation
	for i := range s.f.Conversations {
		c := &s.f.Conversations[i]
		if c.Project == project && (oldest == nil || c.Created.Before(oldest.Created)) {
			oldest = c
		}
	}
	if oldest != nil {
		s.f.Active[project] = oldest.ID
		s.save()
		return *oldest
	}
	c := Conversation{ID: s.newID(), Project: project, Title: "Conversa 1", Created: time.Now(), Updated: time.Now()}
	s.f.Conversations = append(s.f.Conversations, c)
	s.f.Active[project] = c.ID
	s.save()
	return c
}

// Default devolve o id da conversa "de sempre" do projeto (a mais antiga), sem
// mudar qual está ativa — serve para enxergar tarefas de antes de existirem
// conversas (que ficam sem Conv, e contam como dessa conversa).
func (s *Store) Default(project string) string {
	cur := s.Ensure(project) // garante que existe ao menos uma
	s.mu.Lock()
	defer s.mu.Unlock()
	var oldest *Conversation
	for i := range s.f.Conversations {
		c := &s.f.Conversations[i]
		if c.Project == project && (oldest == nil || c.Created.Before(oldest.Created)) {
			oldest = c
		}
	}
	if oldest != nil {
		return oldest.ID
	}
	return cur.ID
}

func (s *Store) find(id string) (Conversation, bool) {
	for _, c := range s.f.Conversations {
		if c.ID == id {
			return c, true
		}
	}
	return Conversation{}, false
}

// List devolve as conversas do projeto, mais recente primeiro.
func (s *Store) List(project string) []Conversation {
	s.mu.Lock()
	defer s.mu.Unlock()
	var out []Conversation
	for _, c := range s.f.Conversations {
		if c.Project == project {
			out = append(out, c)
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Updated.After(out[j].Updated) })
	return out
}

// Create cria uma conversa nova no projeto e já a torna a ativa.
func (s *Store) Create(project, title string) Conversation {
	s.mu.Lock()
	defer s.mu.Unlock()
	if title == "" {
		n := 1
		for _, c := range s.f.Conversations {
			if c.Project == project {
				n++
			}
		}
		title = fmt.Sprintf("Conversa %d", n)
	}
	c := Conversation{ID: s.newID(), Project: project, Title: title, Created: time.Now(), Updated: time.Now()}
	s.f.Conversations = append(s.f.Conversations, c)
	s.f.Active[project] = c.ID
	s.save()
	return c
}

// Switch torna outra conversa do projeto a ativa.
func (s *Store) Switch(project, id string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	c, ok := s.find(id)
	if !ok || c.Project != project {
		return errors.New("conversa não encontrada")
	}
	s.f.Active[project] = id
	s.save()
	return nil
}

func (s *Store) Rename(id, title string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if title == "" {
		return errors.New("escreva um nome")
	}
	for i := range s.f.Conversations {
		if s.f.Conversations[i].ID == id {
			s.f.Conversations[i].Title = title
			s.save()
			return nil
		}
	}
	return errors.New("conversa não encontrada")
}

// Touch atualiza "Updated" (usada quando a conversa recebe uma tarefa ou mensagem,
// para ela subir na lista das mais recentes).
func (s *Store) Touch(id string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for i := range s.f.Conversations {
		if s.f.Conversations[i].ID == id {
			s.f.Conversations[i].Updated = time.Now()
			s.save()
			return
		}
	}
}

// Delete apaga uma conversa (nunca a última do projeto) e devolve a conversa
// que passou a ficar ativa no lugar dela.
func (s *Store) Delete(project, id string) (Conversation, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	var kept []Conversation
	var removed bool
	count := 0
	for _, c := range s.f.Conversations {
		if c.Project == project {
			count++
		}
	}
	if count <= 1 {
		return Conversation{}, errors.New("é a única conversa do projeto; não dá para apagar")
	}
	for _, c := range s.f.Conversations {
		if c.ID == id && c.Project == project {
			removed = true
			continue
		}
		kept = append(kept, c)
	}
	if !removed {
		return Conversation{}, errors.New("conversa não encontrada")
	}
	s.f.Conversations = kept
	var next *Conversation
	for i := range kept {
		if kept[i].Project == project && (next == nil || kept[i].Updated.After(next.Updated)) {
			next = &kept[i]
		}
	}
	if s.f.Active[project] == id && next != nil {
		s.f.Active[project] = next.ID
	}
	s.save()
	if next == nil {
		return Conversation{}, errors.New("conversa não encontrada")
	}
	return *next, nil
}

// DeleteProject apaga todas as conversas de um projeto (ao remover o projeto
// da lista, junto com as tarefas dele).
func (s *Store) DeleteProject(project string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	var kept []Conversation
	for _, c := range s.f.Conversations {
		if c.Project != project {
			kept = append(kept, c)
		}
	}
	s.f.Conversations = kept
	delete(s.f.Active, project)
	s.save()
}
