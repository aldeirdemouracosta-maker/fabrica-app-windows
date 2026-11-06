package tasks

import "testing"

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
