// Package schedule guarda pedidos agendados ("todo dia às 9h", "a cada 2 horas",
// "só uma vez amanhã") e dispara o pedido sozinho na hora certa — como as
// tarefas agendadas do AionUi, mas simples: cron de 5 campos, intervalo em
// minutos ou uma data única.
package schedule

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"
)

type Kind string

const (
	Cron     Kind = "cron"     // 5 campos: minuto hora dia-do-mês mês dia-da-semana
	Interval Kind = "interval" // a cada N minutos
	Once     Kind = "once"     // uma vez, numa data
)

type Schedule struct {
	ID        string    `json:"id"`
	Project   string    `json:"project"`
	Conv      string    `json:"conv,omitempty"` // conversa onde o pedido dispara
	Text      string    `json:"text"`           // o pedido, como se você tivesse digitado
	Kind      Kind      `json:"kind"`
	Cron      string    `json:"cron,omitempty"`
	Minutes   int       `json:"minutes,omitempty"`
	At        time.Time `json:"at,omitempty"`
	Enabled   bool      `json:"enabled"`
	Created   time.Time `json:"created"`
	LastRun   time.Time `json:"last_run,omitempty"`
	NextRun   time.Time `json:"next_run,omitempty"`
	RunsCount int       `json:"runs_count,omitempty"`
}

type Store struct {
	mu   sync.Mutex
	path string
	list []Schedule
	seq  int
}

func Open(dataDir string) *Store {
	s := &Store{path: filepath.Join(dataDir, "agendamentos.json")}
	if b, err := os.ReadFile(s.path); err == nil {
		_ = json.Unmarshal(b, &s.list)
	}
	return s
}

func (s *Store) save() {
	b, err := json.MarshalIndent(s.list, "", "  ")
	if err != nil {
		return
	}
	_ = os.MkdirAll(filepath.Dir(s.path), 0o755)
	_ = os.WriteFile(s.path, b, 0o644)
}

// Add cria um agendamento e calcula a próxima vez que ele dispara.
func (s *Store) Add(project, conv, text string, kind Kind, cronExpr string, minutes int, at time.Time) (Schedule, error) {
	sc := Schedule{Project: project, Conv: conv, Text: text, Kind: kind, Cron: cronExpr, Minutes: minutes, At: at,
		Enabled: true, Created: time.Now()}
	next, err := sc.next(time.Now())
	if err != nil {
		return Schedule{}, err
	}
	sc.NextRun = next
	s.mu.Lock()
	defer s.mu.Unlock()
	s.seq++
	sc.ID = fmt.Sprintf("%d-%d", time.Now().UnixNano(), s.seq)
	s.list = append(s.list, sc)
	s.save()
	return sc, nil
}

// List devolve os agendamentos de um projeto (ou todos, se project == "").
func (s *Store) List(project string) []Schedule {
	s.mu.Lock()
	defer s.mu.Unlock()
	var out []Schedule
	for _, sc := range s.list {
		if project == "" || sc.Project == project {
			out = append(out, sc)
		}
	}
	return out
}

func (s *Store) Remove(id string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	for i, sc := range s.list {
		if sc.ID == id {
			s.list = append(s.list[:i], s.list[i+1:]...)
			s.save()
			return nil
		}
	}
	return errors.New("agendamento não encontrado")
}

func (s *Store) SetEnabled(id string, on bool) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	for i := range s.list {
		if s.list[i].ID == id {
			s.list[i].Enabled = on
			if on {
				if next, err := s.list[i].next(time.Now()); err == nil {
					s.list[i].NextRun = next
				}
			}
			s.save()
			return nil
		}
	}
	return errors.New("agendamento não encontrado")
}

// Due devolve os agendamentos vencidos (NextRun <= now, ligados) e já
// recalcula a próxima vez para cada um (ou desliga, se for "uma vez").
func (s *Store) Due(now time.Time) []Schedule {
	s.mu.Lock()
	defer s.mu.Unlock()
	var due []Schedule
	for i := range s.list {
		sc := &s.list[i]
		if !sc.Enabled || sc.NextRun.IsZero() || sc.NextRun.After(now) {
			continue
		}
		due = append(due, *sc)
		sc.LastRun = now
		sc.RunsCount++
		if sc.Kind == Once {
			sc.Enabled = false
			sc.NextRun = time.Time{}
		} else if next, err := sc.next(now); err == nil {
			sc.NextRun = next
		} else {
			sc.Enabled = false
		}
	}
	if len(due) > 0 {
		s.save()
	}
	return due
}

// next calcula a próxima execução a partir de 'from'.
func (sc *Schedule) next(from time.Time) (time.Time, error) {
	switch sc.Kind {
	case Once:
		if sc.At.After(from) {
			return sc.At, nil
		}
		return time.Time{}, errors.New("a data já passou")
	case Interval:
		if sc.Minutes < 1 {
			return time.Time{}, errors.New("intervalo precisa ser de pelo menos 1 minuto")
		}
		return from.Add(time.Duration(sc.Minutes) * time.Minute), nil
	case Cron:
		return nextCron(sc.Cron, from)
	}
	return time.Time{}, fmt.Errorf("tipo de agendamento desconhecido: %s", sc.Kind)
}

// nextCron entende um cron de 5 campos (minuto hora dia mês dia-da-semana),
// com *, N, N-M, */N e listas N,M,O — o suficiente para "todo dia às 9h" ou
// "de hora em hora". Não cobre o que um cron completo cobre (ex.: nomes de mês).
func nextCron(expr string, from time.Time) (time.Time, error) {
	fields := strings.Fields(expr)
	if len(fields) != 5 {
		return time.Time{}, fmt.Errorf("cron precisa de 5 campos (minuto hora dia mês dia-da-semana): %q", expr)
	}
	mins, err := parseField(fields[0], 0, 59)
	if err != nil {
		return time.Time{}, err
	}
	hours, err := parseField(fields[1], 0, 23)
	if err != nil {
		return time.Time{}, err
	}
	doms, err := parseField(fields[2], 1, 31)
	if err != nil {
		return time.Time{}, err
	}
	months, err := parseField(fields[3], 1, 12)
	if err != nil {
		return time.Time{}, err
	}
	dows, err := parseField(fields[4], 0, 6)
	if err != nil {
		return time.Time{}, err
	}
	t := from.Truncate(time.Minute).Add(time.Minute)
	for i := 0; i < 366*24*60; i++ { // até um ano à frente
		if months[int(t.Month())] && doms[t.Day()] && dows[int(t.Weekday())] && hours[t.Hour()] && mins[t.Minute()] {
			return t, nil
		}
		t = t.Add(time.Minute)
	}
	return time.Time{}, errors.New("não achei uma data para esse cron nos próximos 12 meses")
}

func parseField(f string, lo, hi int) (map[int]bool, error) {
	out := map[int]bool{}
	if f == "*" {
		for i := lo; i <= hi; i++ {
			out[i] = true
		}
		return out, nil
	}
	for _, part := range strings.Split(f, ",") {
		step := 1
		if a, b, ok := strings.Cut(part, "/"); ok {
			part = a
			n, err := strconv.Atoi(b)
			if err != nil || n < 1 {
				return nil, fmt.Errorf("passo inválido: %q", f)
			}
			step = n
		}
		start, end := lo, hi
		if part != "*" {
			if a, b, ok := strings.Cut(part, "-"); ok {
				x, err1 := strconv.Atoi(a)
				y, err2 := strconv.Atoi(b)
				if err1 != nil || err2 != nil {
					return nil, fmt.Errorf("intervalo inválido: %q", f)
				}
				start, end = x, y
			} else {
				n, err := strconv.Atoi(part)
				if err != nil {
					return nil, fmt.Errorf("valor inválido: %q", f)
				}
				start, end = n, n
			}
		}
		if start < lo || end > hi || start > end {
			return nil, fmt.Errorf("fora do intervalo (%d-%d): %q", lo, hi, f)
		}
		for i := start; i <= end; i += step {
			out[i] = true
		}
	}
	return out, nil
}
