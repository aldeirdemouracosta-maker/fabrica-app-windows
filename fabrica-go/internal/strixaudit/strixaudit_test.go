package strixaudit

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"fabrica/internal/config"
	"fabrica/internal/mcpx"
	"fabrica/internal/skills"
)

// sobe o servidor de verdade (node) com as variáveis dadas e devolve o gerente MCP.
func start(t *testing.T, env map[string]string) (*mcpx.Manager, context.Context) {
	t.Helper()
	if _, err := exec.LookPath("node"); err != nil {
		t.Skip("node não disponível")
	}
	path, err := Materialize(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	srv := Server(path)
	srv.Enabled = true
	srv.Env = env
	m := mcpx.NewManager()
	t.Cleanup(m.CloseAll)
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	t.Cleanup(cancel)
	m.Connect(ctx, []config.MCPServer{srv})
	return m, ctx
}

func call(m *mcpx.Manager, ctx context.Context, tool string, args map[string]any) (string, error) {
	r, err := m.Call(ctx, Name+"."+tool, args)
	return r, err
}

func TestServerSpeaksMCPAndExplainsMissingSetup(t *testing.T) {
	root := t.TempDir()
	m, ctx := start(t, map[string]string{"FABRICA_STRIX_ROOTS": root, "STRIX_BIN": "/nao/existe"})
	found := map[string]bool{}
	for _, tl := range m.Tools() {
		if tl.Server == Name {
			found[tl.Name] = true
		}
	}
	for _, n := range []string{"auditar_seguranca", "ler_relatorio_strix", "verificar_strix"} {
		if !found[n] {
			t.Fatalf("falta a ferramenta %s: %v", n, found)
		}
	}
	// sem o Strix instalado: erro que diz como instalar (e não "segurança ok")
	_, err := call(m, ctx, "auditar_seguranca", map[string]any{"alvo": root})
	if err == nil || !strings.Contains(err.Error(), "Strix") {
		t.Fatalf("esperava erro citando o Strix, veio: %v", err)
	}
}

// A trava de alvo: só o que é do usuário. Cada caso recusado vem ANTES de qualquer execução.
func TestTargetGuardRefusesThirdParties(t *testing.T) {
	root := t.TempDir()
	outside := t.TempDir()
	m, ctx := start(t, map[string]string{"FABRICA_STRIX_ROOTS": root})
	refused := []string{
		"https://example.com", "http://8.8.8.8", "http://1.2.3.4:8080/x", "http://172.32.0.1", "http://192.169.0.1",
		"http://localhost.evil.com", "http://127.0.0.1.evil.com", "http://user:pw@localhost:3000",
		"https://github.com/foo/bar", "git@github.com:foo/bar.git", "postman://abc", "alvo-externo.com.br", "ftp://localhost/x",
		outside,
	}
	if runtime.GOOS != "windows" { // no Windows "/etc" nem existe (recusado por outro motivo)
		refused = append(refused, "/etc", "/")
	}
	for _, a := range refused {
		_, err := call(m, ctx, "auditar_seguranca", map[string]any{"alvo": a})
		if err == nil || !strings.Contains(err.Error(), "recusado") && !strings.Contains(err.Error(), "não é local") &&
			!strings.Contains(err.Error(), "não aceito") && !strings.Contains(err.Error(), "não é aceito") && !strings.Contains(err.Error(), "aceitos") {
			t.Errorf("alvo %q deveria ser recusado pela trava, veio: %v", a, err)
		}
		if err != nil && strings.Contains(err.Error(), "não achei o Strix") {
			t.Errorf("alvo %q passou da trava (chegou a procurar o Strix): %v", a, err)
		}
	}
	// 'foco' não pode apontar para outro host
	_, err := call(m, ctx, "auditar_seguranca", map[string]any{"alvo": root, "foco": "teste também https://banco.com.br/login"})
	if err == nil || !strings.Contains(err.Error(), "não local") {
		t.Fatalf("foco com endereço externo deveria ser recusado: %v", err)
	}
	// pasta que é um link para fora das pastas liberadas também é recusada
	if runtime.GOOS != "windows" {
		link := filepath.Join(root, "atalho")
		if err := os.Symlink(outside, link); err == nil {
			_, err := call(m, ctx, "auditar_seguranca", map[string]any{"alvo": link})
			if err == nil || !strings.Contains(err.Error(), "fora das pastas") {
				t.Fatalf("symlink para fora deveria ser recusado: %v", err)
			}
		}
	}
}

// Strix falso (script sh): confere argumentos, teto de gasto, resumo e erros.
func TestAuditWithFakeStrix(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Strix falso é um script sh")
	}
	root := t.TempDir()
	proj := filepath.Join(root, "meuapp")
	if err := os.MkdirAll(proj, 0o755); err != nil {
		t.Fatal(err)
	}
	argsFile := filepath.Join(t.TempDir(), "args.txt")
	fake := filepath.Join(t.TempDir(), "strix")
	script := `#!/bin/sh
printf '%s\n' "$@" > "` + argsFile + `"
if [ "$FAKE_FAIL" = "1" ]; then echo "docker: Cannot connect to the Docker daemon" >&2; exit 1; fi
mkdir -p strix_runs/run-1/vulnerabilities
cat > strix_runs/run-1/vulnerabilities.json <<'J'
[{"id":"vuln-0002","title":"XSS refletido na busca","severity":"medium"},
 {"id":"vuln-0001","title":"SQL injection no login","severity":"critical"}]
J
echo '{"status":"completed","llm_usage":{"cost":1.234}}' > strix_runs/run-1/run.json
echo "# Relatório" > strix_runs/run-1/penetration_test_report.md
echo "Detalhe do SQLi" > strix_runs/run-1/vulnerabilities/vuln-0001.md
exit 2
`
	if err := os.WriteFile(fake, []byte(script), 0o755); err != nil {
		t.Fatal(err)
	}
	env := map[string]string{"FABRICA_STRIX_ROOTS": root, "STRIX_BIN": fake, "STRIX_LLM": "openai/x", "LLM_API_KEY": "k",
		"FABRICA_STRIX_MAX_BUDGET": "3"}
	m, ctx := start(t, env)

	out, err := call(m, ctx, "auditar_seguranca", map[string]any{"alvo": proj, "orcamento_usd": 999, "foco": "login"})
	if err != nil {
		t.Fatalf("auditoria: %v", err)
	}
	if !strings.Contains(out, "2 falha(s)") || strings.Index(out, "SQL injection") > strings.Index(out, "XSS refletido") ||
		!strings.Contains(out, "[CRITICAL]") || !strings.Contains(out, "US$ 1.23") || !strings.Contains(out, "penetration_test_report.md") {
		t.Fatalf("resumo inesperado (crítica deve vir antes da média):\n%s", out)
	}
	b, _ := os.ReadFile(argsFile)
	got := string(b)
	for _, want := range []string{"-n\n", "--target\n" + proj + "\n", "--scan-mode\nquick\n", "--max-budget\n3\n", "SOMENTE os alvos informados", "FOCO: login"} {
		if !strings.Contains(got, want) {
			t.Errorf("argumentos do strix sem %q:\n%s", want, got)
		}
	}

	// ler o relatório depois (com detalhe de uma falha); pasta arbitrária é recusada
	dirLine := out[strings.Index(out, "Relatório completo: ")+len("Relatório completo: "):]
	runDir := filepath.Dir(strings.TrimSpace(strings.SplitN(dirLine, "\n", 2)[0]))
	rd, err := call(m, ctx, "ler_relatorio_strix", map[string]any{"pasta": runDir, "id": "vuln-0001"})
	if err != nil || !strings.Contains(rd, "Detalhe do SQLi") {
		t.Fatalf("ler relatório: %v %q", err, rd)
	}
	if _, err := call(m, ctx, "ler_relatorio_strix", map[string]any{"pasta": "/etc"}); err == nil {
		t.Fatal("ler_relatorio_strix aceitou uma pasta que não é do Strix")
	}

	// endereço local passa pela trava
	if _, err := call(m, ctx, "auditar_seguranca", map[string]any{"alvo": "http://localhost:3000"}); err != nil {
		t.Fatalf("localhost deveria passar: %v", err)
	}
	b, _ = os.ReadFile(argsFile)
	if !strings.Contains(string(b), "http://localhost:3000/") {
		t.Fatalf("alvo local não chegou ao strix: %s", b)
	}

	// falha do Strix (Docker fora do ar): nunca vira "nenhuma falha encontrada"
	env["FAKE_FAIL"] = "1"
	m2, ctx2 := start(t, env)
	_, err = call(m2, ctx2, "auditar_seguranca", map[string]any{"alvo": proj})
	if err == nil || !strings.Contains(err.Error(), "NÃO terminou") || !strings.Contains(err.Error(), "Docker") {
		t.Fatalf("falha do strix deveria ser erro claro: %v", err)
	}
}

func TestStrixEnv(t *testing.T) {
	e := config.Strix{LLM: "openai/gpt-5", APIKey: "k"}.Env([]string{"/a", "/b"})
	if e["STRIX_LLM"] != "openai/gpt-5" || e["LLM_API_KEY"] != "k" || e["FABRICA_STRIX_MAX_BUDGET"] != "5" ||
		!strings.Contains(e["FABRICA_STRIX_ROOTS"], "/a") {
		t.Fatalf("env: %v", e)
	}
}

// O ciclo corrigir: audita, "corrige", audita de novo e compara (Strix falso com contador).
func TestFixLoopCompare(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Strix falso é um script sh")
	}
	root := t.TempDir()
	proj := filepath.Join(root, "app")
	if err := os.MkdirAll(proj, 0o755); err != nil {
		t.Fatal(err)
	}
	count := filepath.Join(t.TempDir(), "n")
	fake := filepath.Join(t.TempDir(), "strix")
	script := `#!/bin/sh
n=$(cat "` + count + `" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "` + count + `"
mkdir -p strix_runs/run-$n/vulnerabilities
if [ "$n" = "1" ]; then
cat > strix_runs/run-$n/vulnerabilities.json <<'J'
[{"id":"a1","title":"SQL injection no login","severity":"critical"},
 {"id":"a2","title":"XSS refletido na busca","severity":"medium"},
 {"id":"a3","title":"Cookie de sessão sem HttpOnly","severity":"low"}]
J
else
cat > strix_runs/run-$n/vulnerabilities.json <<'J'
[{"id":"b1","title":"XSS refletido na página de busca","severity":"medium"},
 {"id":"b2","title":"Cabeçalho CSP ausente","severity":"low"}]
J
fi
echo '{"status":"completed"}' > strix_runs/run-$n/run.json
exit 2
`
	if err := os.WriteFile(fake, []byte(script), 0o755); err != nil {
		t.Fatal(err)
	}
	m, ctx := start(t, map[string]string{"FABRICA_STRIX_ROOTS": root, "STRIX_BIN": fake, "STRIX_LLM": "x/y", "LLM_API_KEY": "k"})
	runOf := func() string {
		out, err := call(m, ctx, "auditar_seguranca", map[string]any{"alvo": proj})
		if err != nil {
			t.Fatal(err)
		}
		i := strings.Index(out, "Pasta da execução: ")
		if i < 0 {
			t.Fatalf("o resultado precisa informar a pasta da execução:\n%s", out)
		}
		return strings.TrimSpace(strings.SplitN(out[i+len("Pasta da execução: "):], "\n", 2)[0])
	}
	antes, depois := runOf(), runOf()
	out, err := call(m, ctx, "comparar_auditorias", map[string]any{"antes": antes, "depois": depois})
	if err != nil {
		t.Fatal(err)
	}
	sec := func(name string) string { // trecho entre "NOME (" e o próximo bloco em maiúsculas
		i := strings.Index(out, name)
		if i < 0 {
			t.Fatalf("sem a seção %s:\n%s", name, out)
		}
		rest := out[i+len(name):]
		for _, nx := range []string{"\nCORRIGIDAS", "\nAINDA PRESENTES", "\nNOVAS", "\nObs."} {
			if j := strings.Index(rest, nx); j >= 0 {
				rest = rest[:j]
			}
		}
		return rest
	}
	fixed, stays, news := sec("CORRIGIDAS"), sec("AINDA PRESENTES"), sec("NOVAS")
	if !strings.Contains(fixed, "SQL injection") || !strings.Contains(fixed, "Cookie") || strings.Contains(fixed, "XSS") {
		t.Errorf("corrigidas:%s", fixed)
	}
	if !strings.Contains(stays, "XSS") || strings.Contains(stays, "SQL") {
		t.Errorf("ainda presentes:%s", stays)
	}
	if !strings.Contains(news, "CSP") || strings.Contains(news, "XSS") {
		t.Errorf("novas:%s", news)
	}
	// só aceita pastas de execução do Strix
	if _, err := call(m, ctx, "comparar_auditorias", map[string]any{"antes": "/etc", "depois": depois}); err == nil {
		t.Error("comparar aceitou uma pasta que não é do Strix")
	}
}

// A skill de correção só pode citar ferramentas que o servidor realmente tem.
func TestFixSkillMatchesTools(t *testing.T) {
	m, _ := start(t, map[string]string{})
	have := map[string]bool{}
	for _, tl := range m.Tools() {
		if tl.Server == Name {
			have[tl.Name] = true
		}
	}
	sk, ok := skills.Find(skills.All("", t.TempDir(), nil), "corrigir-seguranca")
	if !ok {
		t.Fatal("falta a skill embutida corrigir-seguranca")
	}
	body := sk.Body()
	for _, name := range []string{"verificar_strix", "auditar_seguranca", "ler_relatorio_strix", "comparar_auditorias"} {
		if !have[name] {
			t.Errorf("o servidor não tem a ferramenta %s", name)
		}
		if !strings.Contains(body, "Strix."+name) {
			t.Errorf("a skill não cita Strix.%s", name)
		}
	}
	// os termos que ligam o servidor ao pedido também aparecem no texto da skill
	if !strings.Contains(strings.ToLower(body), "segurança") {
		t.Error("o texto da skill precisa conter 'segurança' (palavra que ativa as ferramentas Strix)")
	}
}
