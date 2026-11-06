package schedule

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestIntervalAndOnceDue(t *testing.T) {
	s := Open(t.TempDir())
	sc, err := s.Add("/p", "c1", "roda os testes", Interval, "", 10, time.Time{})
	if err != nil {
		t.Fatal(err)
	}
	if time.Until(sc.NextRun) > 11*time.Minute {
		t.Fatalf("próxima execução errada: %v", sc.NextRun)
	}
	once, err := s.Add("/p", "c1", "só uma vez", Once, "", 0, time.Now().Add(5*time.Minute))
	if err != nil {
		t.Fatal(err)
	}
	if len(s.Due(time.Now())) != 0 {
		t.Fatal("nada deveria estar vencido ainda")
	}
	due := s.Due(time.Now().Add(11 * time.Minute))
	if len(due) != 2 {
		t.Fatalf("esperava 2 vencidos, veio %d", len(due))
	}
	list := s.List("/p")
	for _, x := range list {
		if x.ID == sc.ID && x.NextRun.Before(time.Now().Add(10*time.Minute)) {
			t.Fatal("o intervalo deveria ter recalculado a próxima execução")
		}
		if x.ID == once.ID && x.Enabled {
			t.Fatal("'uma vez' deveria desligar sozinho depois de rodar")
		}
	}
}

func TestOnceInThePastRejected(t *testing.T) {
	s := Open(t.TempDir())
	if _, err := s.Add("/p", "c1", "x", Once, "", 0, time.Now().Add(-time.Hour)); err == nil {
		t.Fatal("data no passado deveria ser recusada")
	}
}

func TestCronDailyAtNine(t *testing.T) {
	s := Open(t.TempDir())
	from := time.Date(2026, 1, 5, 10, 30, 0, 0, time.UTC) // já passou das 9h
	sc, err := s.Add("/p", "c1", "resumo diário", Cron, "0 9 * * *", 0, time.Time{})
	if err != nil {
		t.Fatal(err)
	}
	next, err := sc.next(from)
	if err != nil {
		t.Fatal(err)
	}
	if next.Day() != 6 || next.Hour() != 9 || next.Minute() != 0 {
		t.Fatalf("esperava amanhã às 9h, veio %v", next)
	}
}

func TestCronEveryTwoHours(t *testing.T) {
	sc := Schedule{Kind: Cron, Cron: "0 */2 * * *"}
	from := time.Date(2026, 1, 5, 10, 59, 0, 0, time.UTC)
	next, err := sc.next(from)
	if err != nil {
		t.Fatal(err)
	}
	if next.Hour() != 12 || next.Minute() != 0 {
		t.Fatalf("esperava 12:00, veio %v", next)
	}
}

func TestInvalidCronRejected(t *testing.T) {
	s := Open(t.TempDir())
	if _, err := s.Add("/p", "c1", "x", Cron, "não é cron", 0, time.Time{}); err == nil {
		t.Fatal("cron inválido deveria ser recusado")
	}
	if _, err := s.Add("/p", "c1", "x", Cron, "60 * * * *", 0, time.Time{}); err == nil {
		t.Fatal("minuto 60 é inválido")
	}
}

func TestPersistsAcrossReopen(t *testing.T) {
	dir := t.TempDir()
	s := Open(dir)
	sc, _ := s.Add("/p", "c1", "backup", Interval, "", 30, time.Time{})
	s2 := Open(dir)
	list := s2.List("")
	if len(list) != 1 || list[0].ID != sc.ID {
		t.Fatalf("não persistiu: %+v", list)
	}
	if err := s2.SetEnabled(sc.ID, false); err != nil {
		t.Fatal(err)
	}
	if err := s2.Remove(sc.ID); err != nil {
		t.Fatal(err)
	}
	if len(s2.List("")) != 0 {
		t.Fatal("remover não funcionou")
	}
	if err := s2.Remove("não existe"); err == nil {
		t.Fatal("remover um id inexistente deveria dar erro")
	}
	if _, err := os.Stat(filepath.Join(dir, "agendamentos.json")); err != nil {
		t.Fatal("deveria ter gravado o arquivo")
	}
}
