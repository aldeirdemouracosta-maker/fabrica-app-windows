package ai

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func newServer(t *testing.T, handler http.HandlerFunc) *Client {
	t.Helper()
	srv := httptest.NewServer(handler)
	t.Cleanup(srv.Close)
	return New(Options{BaseURL: srv.URL + "/v1", Model: "modelo-teste"})
}

var tools = []Tool{
	{Name: "edit_file", Description: "edita um arquivo", Parameters: map[string]any{
		"type": "object", "properties": map[string]any{
			"thought": map[string]any{"type": "string"}, "path": map[string]any{"type": "string"},
		},
	}},
}

func TestChatToolsReturnsCall(t *testing.T) {
	c := newServer(t, func(w http.ResponseWriter, r *http.Request) {
		var req map[string]any
		json.NewDecoder(r.Body).Decode(&req)
		if req["tools"] == nil || req["tool_choice"] != "required" {
			t.Fatal("deveria mandar tools e tool_choice=required")
		}
		w.Write([]byte(`{"choices":[{"message":{"tool_calls":[{"function":{"name":"edit_file","arguments":"{\"thought\":\"ok\",\"path\":\"a.go\"}"}}]}}]}`))
	})
	call, ok, text, err := c.ChatTools(context.Background(), []Message{{Role: "user", Content: "x"}}, tools)
	if err != nil || !ok || text != "" {
		t.Fatalf("ok=%v text=%q err=%v", ok, text, err)
	}
	if call.Name != "edit_file" {
		t.Fatalf("nome errado: %s", call.Name)
	}
	var args struct{ Path string }
	json.Unmarshal(call.Args, &args)
	if args.Path != "a.go" {
		t.Fatalf("args errados: %s", call.Args)
	}
}

func TestChatToolsNoCallReturnsText(t *testing.T) {
	c := newServer(t, func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte(`{"choices":[{"message":{"content":"não sei o que fazer"}}]}`))
	})
	call, ok, text, err := c.ChatTools(context.Background(), nil, tools)
	if err != nil || ok || text != "não sei o que fazer" || call.Name != "" {
		t.Fatalf("ok=%v text=%q call=%+v err=%v", ok, text, call, err)
	}
}

func TestChatToolsFallsBackWhenServerRejectsTools(t *testing.T) {
	n := 0
	c := newServer(t, func(w http.ResponseWriter, r *http.Request) {
		n++
		var req map[string]any
		json.NewDecoder(r.Body).Decode(&req)
		if n == 1 {
			if req["tools"] == nil {
				t.Fatal("a primeira tentativa deveria mandar tools")
			}
			w.WriteHeader(http.StatusBadRequest)
			return
		}
		if req["tools"] != nil {
			t.Fatal("a segunda tentativa não deveria mandar tools")
		}
		w.Write([]byte(`{"choices":[{"message":{"content":"sem tool calling aqui"}}]}`))
	})
	call, ok, text, err := c.ChatTools(context.Background(), nil, tools)
	if err != nil || ok || text != "sem tool calling aqui" || call.Name != "" {
		t.Fatalf("ok=%v text=%q err=%v", ok, text, err)
	}
	if n != 2 {
		t.Fatalf("esperava 2 tentativas, teve %d", n)
	}
}

func TestChatToolsRealErrorPropagates(t *testing.T) {
	c := newServer(t, func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
		w.Write([]byte("explodiu"))
	})
	// 500 é tratado como recusa de "tools" (retry sem), e a 2ª tentativa também
	// vem 500 → aí sim é erro de verdade.
	_, ok, _, err := c.ChatTools(context.Background(), nil, tools)
	if err == nil || ok {
		t.Fatalf("esperava erro, veio ok=%v err=%v", ok, err)
	}
}
