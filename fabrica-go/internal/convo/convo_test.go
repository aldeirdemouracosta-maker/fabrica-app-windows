package convo

import "testing"

func TestEnsureCreatesFirstAndIsStable(t *testing.T) {
	s := Open(t.TempDir())
	a := s.Ensure("/p")
	if a.Title != "Conversa 1" {
		t.Fatalf("título errado: %q", a.Title)
	}
	b := s.Ensure("/p")
	if a.ID != b.ID {
		t.Fatal("Ensure deveria devolver sempre a mesma enquanto não houver outra")
	}
}

func TestCreateSwitchAndList(t *testing.T) {
	s := Open(t.TempDir())
	first := s.Ensure("/p")
	second := s.Create("/p", "")
	if second.Title != "Conversa 2" {
		t.Fatalf("título automático errado: %q", second.Title)
	}
	if active := s.Ensure("/p"); active.ID != second.ID {
		t.Fatal("criar deveria tornar a nova ativa")
	}
	if err := s.Switch("/p", first.ID); err != nil {
		t.Fatal(err)
	}
	if active := s.Ensure("/p"); active.ID != first.ID {
		t.Fatal("trocar não funcionou")
	}
	if err := s.Switch("/p", "não-existe"); err == nil {
		t.Fatal("deveria recusar id inexistente")
	}
	if err := s.Switch("/outro-projeto", second.ID); err == nil {
		t.Fatal("deveria recusar conversa de outro projeto")
	}
	list := s.List("/p")
	if len(list) != 2 {
		t.Fatalf("esperava 2, veio %d", len(list))
	}
}

func TestRenameAndDeleteKeepsAtLeastOne(t *testing.T) {
	s := Open(t.TempDir())
	first := s.Ensure("/p")
	if err := s.Rename(first.ID, "Bug do login"); err != nil {
		t.Fatal(err)
	}
	if _, err := s.Delete("/p", first.ID); err == nil {
		t.Fatal("não deveria apagar a última conversa do projeto")
	}
	second := s.Create("/p", "outra")
	next, err := s.Delete("/p", second.ID)
	if err != nil || next.ID != first.ID {
		t.Fatalf("deveria sobrar a primeira: %+v %v", next, err)
	}
	if list := s.List("/p"); len(list) != 1 {
		t.Fatalf("esperava 1 restante, veio %d", len(list))
	}
	if err := s.Rename(first.ID, ""); err == nil {
		t.Fatal("nome vazio deveria ser recusado")
	}
}

func TestDeleteProjectRemovesEverything(t *testing.T) {
	s := Open(t.TempDir())
	s.Ensure("/p")
	s.Create("/p", "x")
	s.DeleteProject("/p")
	if len(s.List("/p")) != 0 {
		t.Fatal("DeleteProject deveria apagar tudo")
	}
	// depois de apagado, Ensure cria uma nova (projeto reaberto)
	c := s.Ensure("/p")
	if c.Title != "Conversa 1" {
		t.Fatalf("deveria recriar do zero: %+v", c)
	}
}

func TestPersistsAcrossReopen(t *testing.T) {
	dir := t.TempDir()
	s := Open(dir)
	c := s.Create("/p", "persistida")
	s2 := Open(dir)
	if active := s2.Ensure("/p"); active.ID != c.ID || active.Title != "persistida" {
		t.Fatalf("não persistiu: %+v", active)
	}
}
