package engine

import (
	"context"
	"fmt"
	"strings"
	"sync"
	"time"

	"fabrica/internal/ai"
)

// Lugares onde os servidores de IA locais costumam ficar.
var knownServers = []struct{ Name, URL string }{
	{"llama-server", "http://localhost:8080/v1"},
	{"LM Studio", "http://localhost:1234/v1"},
	{"Ollama", "http://localhost:11434/v1"},
	{"Jan", "http://localhost:1337/v1"},
	{"KoboldCpp", "http://localhost:5001/v1"},
	{"vLLM", "http://localhost:8000/v1"},
	{"llama-server", "http://localhost:8081/v1"},
}

// probeAI testa os endereços conhecidos ao mesmo tempo e devolve o primeiro
// (na ordem da lista) que tem um modelo carregado.
func probeAI(candidates []struct{ Name, URL string }) (name, url, model string, ok bool) {
	type hit struct {
		i     int
		model string
	}
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	hits := make(chan hit, len(candidates))
	var wg sync.WaitGroup
	for i, c := range candidates {
		wg.Add(1)
		go func(i int, u string) {
			defer wg.Done()
			if m, err := ai.New(ai.Options{BaseURL: u, Model: "auto", Timeout: 3 * time.Second}).Model(ctx); err == nil {
				hits <- hit{i, m}
			}
		}(i, c.URL)
	}
	wg.Wait()
	close(hits)
	best := -1
	for h := range hits {
		if best < 0 || h.i < best {
			best, model = h.i, h.model
		}
	}
	if best < 0 {
		return "", "", "", false
	}
	return candidates[best].Name, candidates[best].URL, model, true
}

// ListModels lista os modelos de um endereço e diz qual o "auto" escolheria.
func (e *Engine) ListModels(baseURL, key string) (models []string, auto string, err error) {
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	models, err = ai.New(ai.Options{BaseURL: baseURL, APIKey: key}).Models(ctx)
	if err != nil || len(models) == 0 {
		return models, "", err
	}
	return models, ai.PickModel(models), nil
}

var findMu sync.Mutex

// ensureAI garante uma IA respondendo: se a configurada não responde, procura
// nos endereços conhecidos e passa a usar a que achar (salvando nos Ajustes).
func (e *Engine) ensureAI() error {
	findMu.Lock()
	defer findMu.Unlock()
	e.mu.Lock()
	c, cfg := e.client, e.cfg
	e.mu.Unlock()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	err := c.Health(ctx)
	cancel()
	if err == nil {
		return nil
	}
	if !cfg.IsLocal() { // nuvem: não troca de servidor sozinho
		return fmt.Errorf("a IA na nuvem não respondeu: %v (confira a chave de API e o modelo nos Ajustes)", err)
	}
	var others []struct{ Name, URL string }
	for _, k := range knownServers {
		if !strings.EqualFold(strings.TrimRight(k.URL, "/"), strings.TrimRight(cfg.BaseURL, "/")) {
			others = append(others, k)
		}
	}
	name, url, model, ok := probeAI(others)
	if !ok {
		return fmt.Errorf("nenhuma IA respondendo. Procurei em %s e nos endereços do llama-server (8080), "+
			"LM Studio (1234) e Ollama (11434). Abra o servidor de IA (e carregue um modelo) e tente de novo", cfg.BaseURL)
	}
	cfg.BaseURL, cfg.Model = url, "auto"
	if err := e.SaveConfig(cfg); err != nil {
		return err
	}
	e.ui.Emit("notice", fmt.Sprintf("Achei a IA no %s (%s, modelo %s) e passei a usar.", name, url, model))
	return nil
}
