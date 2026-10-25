package engine

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestEnsureAIFindsAnotherServer(t *testing.T) {
	e, _, ui, _ := setup(t, nil)
	lm := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte(`{"data":[{"id":"qwen2.5-coder-7b"}]}`))
	}))
	defer lm.Close()
	old := knownServers
	knownServers = []struct{ Name, URL string }{{"Desligado", "http://127.0.0.1:1/v1"}, {"LM Studio", lm.URL + "/v1"}}
	defer func() { knownServers = old }()
	cfg := e.Config()
	cfg.BaseURL = "http://127.0.0.1:2/v1" // nada aqui
	e.SaveConfig(cfg)

	ok, msg := e.CheckAI()
	if !ok || !strings.Contains(msg, "qwen2.5-coder-7b") {
		t.Fatalf("%v %s", ok, msg)
	}
	if e.Config().BaseURL != lm.URL+"/v1" {
		t.Fatalf("não passou a usar o servidor achado: %s", e.Config().BaseURL)
	}
	time.Sleep(50 * time.Millisecond)
	ui.mu.Lock()
	defer ui.mu.Unlock()
	if !strings.Contains(strings.Join(ui.events, " "), "notice") {
		t.Fatal("não avisou que trocou de servidor")
	}
}

func TestEnsureAINothingFound(t *testing.T) {
	e, _, _, _ := setup(t, nil)
	old := knownServers
	knownServers = []struct{ Name, URL string }{{"Desligado", "http://127.0.0.1:1/v1"}}
	defer func() { knownServers = old }()
	cfg := e.Config()
	cfg.BaseURL = "http://127.0.0.1:2/v1"
	e.SaveConfig(cfg)
	if ok, msg := e.CheckAI(); ok || !strings.Contains(msg, "LM Studio (1234)") {
		t.Fatalf("%v %s", ok, msg)
	}
}

func TestFindAIForSettingsButton(t *testing.T) {
	e, _, _, _ := setup(t, nil)
	lm := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte(`{"data":[{"id":"qwen"}]}`))
	}))
	defer lm.Close()
	old := knownServers
	knownServers = []struct{ Name, URL string }{{"LM Studio", lm.URL + "/v1"}}
	defer func() { knownServers = old }()
	if ok, _ := e.CheckAIAt("http://127.0.0.1:2/v1", "auto", ""); ok {
		t.Fatal("endereço vazio não pode responder")
	}
	if name, url, _, ok := e.FindAI(); !ok || name != "LM Studio" || url != lm.URL+"/v1" {
		t.Fatalf("%v %s %s", ok, name, url)
	}
}
