// Package tasks guarda as tarefas pedidas à IA. Cada tarefa pode ser apagada;
// as concluídas somem da tela sozinhas (ficam no histórico até você limpar).
package tasks

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"sync"
	"time"
)

const (
	Queued    = "na fila"
	Running   = "trabalhando"
	Review    = "para revisar" // nível Sugerir ou testes falhando
	Applied   = "aplicada"
	NoChanges = "sem mudanças"
	Answered  = "análise" // tarefa só de leitura que respondeu uma pergunta
	Failed    = "falhou"
	Cancelled = "cancelada"
	Undone    = "desfeita"
)

// Step é uma etapa do agente, com o que ele pensou, fez e o resultado.
type Step struct {
	N       int    `json:"n"`
	Action  string `json:"action"`
	Target  string `json:"target"`
	Thought string `json:"thought"`
	OK      bool   `json:"ok"`
	Output  string `json:"output"`
}

type Task struct {
	ID         string    `json:"id"`
	Project    string    `json:"project"`
	Goal       string    `json:"goal"`
	Green      bool      `json:"green"`
	Status     string    `json:"status"`
	Summary    string    `json:"summary"`
	Diff       string    `json:"diff"`
	Files      []string  `json:"files"`
	Checkpoint string    `json:"checkpoint,omitempty"`
	Commit     string    `json:"commit,omitempty"` // hash do commit automático no git
	Gates      string    `json:"gates"`
	Log        []string  `json:"log"`
	Steps      []Step    `json:"steps,omitempty"`
	Engine     string    `json:"engine,omitempty"`    // agente externo que fez a tarefa ("" = Fábrica)
	Assistant  string    `json:"assistant,omitempty"` // assistente usado
	Conv       string    `json:"conv,omitempty"`      // conversa (projeto pode ter várias); vazio = a mais antiga
	Created    time.Time `json:"created"`
	Updated    time.Time `json:"updated"`
}

// Active: aparece na lista principal.
func (t Task) Active() bool {
	return t.Status == Queued || t.Status == Running || t.Status == Review || t.Status == Failed
}

type Store struct {
	path string
	mu   sync.Mutex
	list []*Task
	seq  int
}

func Open(dataDir string) *Store {
	s := &Store{path: filepath.Join(dataDir, "tarefas.json")}
	if b, err := os.ReadFile(s.path); err == nil {
		_ = json.Unmarshal(b, &s.list)
	}
	// Tarefas que estavam rodando quando o programa fechou não continuam sozinhas.
	for _, t := range s.list {
		if t.Status == Running || t.Status == Queued {
			t.Status = Cancelled
		}
	}
	return s
}

func (s *Store) saveLocked() {
	if err := os.MkdirAll(filepath.Dir(s.path), 0o755); err != nil {
		return
	}
	b, _ := json.MarshalIndent(s.list, "", " ")
	tmp := s.path + ".tmp"
	if os.WriteFile(tmp, b, 0o644) == nil {
		_ = os.Rename(tmp, s.path)
	}
}

func (s *Store) Add(project, goal string, green bool) *Task {
	return s.AddConv(project, "", goal, green)
}

// AddConv cria a tarefa já associada a uma conversa do projeto.
func (s *Store) AddConv(project, conv, goal string, green bool) *Task {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.seq++
	now := time.Now()
	t := &Task{ID: fmt.Sprintf("%d-%d", now.UnixNano(), s.seq), Project: project, Conv: conv, Goal: goal,
		Green: green, Status: Queued, Created: now, Updated: now}
	s.list = append(s.list, t)
	s.saveLocked()
	return t
}

// Update aplica fn na tarefa e salva.
func (s *Store) Update(id string, fn func(*Task)) (Task, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for _, t := range s.list {
		if t.ID == id {
			fn(t)
			t.Updated = time.Now()
			s.saveLocked()
			return *t, true
		}
	}
	return Task{}, false
}

func (s *Store) Get(id string) (Task, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for _, t := range s.list {
		if t.ID == id {
			return *t, true
		}
	}
	return Task{}, false
}

// Delete apaga uma tarefa (não mexe nos arquivos do projeto).
func (s *Store) Delete(id string) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	for i, t := range s.list {
		if t.ID == id {
			if t.Status == Running {
				return false
			}
			s.list = append(s.list[:i], s.list[i+1:]...)
			s.saveLocked()
			return true
		}
	}
	return false
}

// DeleteProject apaga todas as tarefas de um projeto (menos uma rodando agora).
func (s *Store) DeleteProject(project string) int {
	s.mu.Lock()
	defer s.mu.Unlock()
	kept, n := s.list[:0], 0
	for _, t := range s.list {
		if t.Project == project && t.Status != Running {
			n++
			continue
		}
		kept = append(kept, t)
	}
	s.list = kept
	s.saveLocked()
	return n
}

// ClearFinished apaga as tarefas encerradas do projeto (todas se project == "").
func (s *Store) ClearFinished(project string) int {
	s.mu.Lock()
	defer s.mu.Unlock()
	kept, n := s.list[:0], 0
	for _, t := range s.list {
		if (project == "" || t.Project == project) && !t.Active() {
			n++
			continue
		}
		kept = append(kept, t)
	}
	s.list = kept
	s.saveLocked()
	return n
}

// List devolve as tarefas do projeto, mais novas primeiro.
func (s *Store) List(project string) []Task {
	s.mu.Lock()
	defer s.mu.Unlock()
	var out []Task
	for _, t := range s.list {
		if project == "" || t.Project == project {
			out = append(out, *t)
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Created.After(out[j].Created) })
	return out
}

// ListConv devolve só as tarefas de uma conversa do projeto, mais novas
// primeiro. defaultConv é o id da conversa "mais antiga" do projeto: tarefas
// de antes de existirem conversas (Conv == "") contam como dela.
func (s *Store) ListConv(project, conv, defaultConv string) []Task {
	all := s.List(project)
	out := all[:0:0]
	for _, t := range all {
		c := t.Conv
		if c == "" {
			c = defaultConv
		}
		if c == conv {
			out = append(out, t)
		}
	}
	return out
}

// ClearFinishedConv apaga as tarefas encerradas de uma conversa do projeto.
func (s *Store) ClearFinishedConv(project, conv, defaultConv string) int {
	s.mu.Lock()
	defer s.mu.Unlock()
	kept, n := s.list[:0], 0
	for _, t := range s.list {
		c := t.Conv
		if c == "" {
			c = defaultConv
		}
		if t.Project == project && c == conv && !t.Active() {
			n++
			continue
		}
		kept = append(kept, t)
	}
	s.list = kept
	s.saveLocked()
	return n
}

// DeleteConv apaga as tarefas de uma conversa específica (quando ela é apagada).
func (s *Store) DeleteConv(project, conv, defaultConv string) int {
	s.mu.Lock()
	defer s.mu.Unlock()
	kept, n := s.list[:0], 0
	for _, t := range s.list {
		c := t.Conv
		if c == "" {
			c = defaultConv
		}
		if t.Project == project && c == conv && t.Status != Running {
			n++
			continue
		}
		kept = append(kept, t)
	}
	s.list = kept
	s.saveLocked()
	return n
}

// NextQueued devolve a tarefa mais antiga na fila.
func (s *Store) NextQueued() (Task, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for _, t := range s.list {
		if t.Status == Queued {
			return *t, true
		}
	}
	return Task{}, false
}

// ClaimNext pega a tarefa mais antiga na fila que combine com pred (pred pode
// ser nil, pegando a primeira) e já marca como "trabalhando" antes de devolver
// — tudo sob o mesmo lock, para duas goroutines nunca pegarem a mesma tarefa.
func (s *Store) ClaimNext(pred func(Task) bool) (Task, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for _, t := range s.list {
		if t.Status != Queued || (pred != nil && !pred(*t)) {
			continue
		}
		t.Status = Running
		t.Updated = time.Now()
		s.saveLocked()
		return *t, true
	}
	return Task{}, false
}
