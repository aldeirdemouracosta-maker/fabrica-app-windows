package tasks

import (
	"strings"
	"sync"
	"testing"
)

func TestListConvAndDeleteConv(t *testing.T) {
	s := Open(t.TempDir())
	legacy := s.Add("/p", "tarefa antiga sem conversa", false) // Conv == ""
	a := s.AddConv("/p", "conv-a", "tarefa da conv a", false)
	s.AddConv("/p", "conv-b", "tarefa da conv b", false)

	// a conversa "padrão" (default) herda as tarefas antigas sem Conv
	def := s.ListConv("/p", "conv-a", "conv-a")
	if len(def) != 2 {
		t.Fatalf("esperava 2 (antiga + da conv-a), veio %d: %+v", len(def), def)
	}
	notDefault := s.ListConv("/p", "conv-a", "conv-b")
	if len(notDefault) != 1 || notDefault[0].ID != a.ID {
		t.Fatalf("sem ser a padrão, só a própria: %+v", notDefault)
	}

	n := s.DeleteConv("/p", "conv-b", "conv-a")
	if n != 1 {
		t.Fatalf("esperava apagar 1, apagou %d", n)
	}
	if len(s.List("/p")) != 2 {
		t.Fatal("deveria restar 2 (a antiga e a da conv-a)")
	}
	if _, ok := s.Get(legacy.ID); !ok {
		t.Fatal("a tarefa antiga não deveria ter sido tocada")
	}
}

func TestClaimNextIsAtomicAndFiltered(t *testing.T) {
	s := Open(t.TempDir())
	a := s.Add("/p", "a", false)
	b := s.Add("/p", "b", false)
	// só pega tarefas cujo Goal começa com "b"
	got, ok := s.ClaimNext(func(t Task) bool { return strings.HasPrefix(t.Goal, "b") })
	if !ok || got.ID != b.ID || got.Status != Running {
		t.Fatalf("got=%+v ok=%v", got, ok)
	}
	if tk, _ := s.Get(b.ID); tk.Status != Running {
		t.Fatalf("a tarefa deveria ficar 'trabalhando': %+v", tk)
	}
	// chamar de novo não pega a mesma (já não está mais na fila)
	if _, ok := s.ClaimNext(func(t Task) bool { return strings.HasPrefix(t.Goal, "b") }); ok {
		t.Fatal("não deveria reclamar a mesma tarefa duas vezes")
	}
	got2, ok := s.ClaimNext(nil)
	if !ok || got2.ID != a.ID {
		t.Fatalf("deveria sobrar só a tarefa a: %+v", got2)
	}
}

func TestClaimNextConcurrentNeverDuplicates(t *testing.T) {
	s := Open(t.TempDir())
	const n = 30
	for i := 0; i < n; i++ {
		s.Add("/p", "t", false)
	}
	claimed := make(chan string, n*2)
	var wg sync.WaitGroup
	for w := 0; w < 5; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for {
				t, ok := s.ClaimNext(nil)
				if !ok {
					return
				}
				claimed <- t.ID
			}
		}()
	}
	wg.Wait()
	close(claimed)
	seen := map[string]int{}
	for id := range claimed {
		seen[id]++
	}
	if len(seen) != n {
		t.Fatalf("esperava %d tarefas únicas, veio %d", n, len(seen))
	}
	for id, c := range seen {
		if c != 1 {
			t.Fatalf("tarefa %s reclamada %d vezes", id, c)
		}
	}
}
