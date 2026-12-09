package envcheck

import (
	"runtime"
	"testing"
)

func TestRunReportsOSAndItems(t *testing.T) {
	r := Run()
	if r.OS != runtime.GOOS {
		t.Fatalf("OS = %q, queria %q", r.OS, runtime.GOOS)
	}
	if r.Arch == "" {
		t.Fatal("Arch vazio")
	}
	if len(r.Items) == 0 {
		t.Fatal("nenhum item verificado")
	}
	// Todo item precisa de nome e grupo; o que não foi achado deve dar uma dica.
	for _, it := range r.Items {
		if it.Name == "" || it.Group == "" {
			t.Errorf("item sem nome/grupo: %+v", it)
		}
		if !it.Found && it.Hint == "" && !it.Optional {
			t.Errorf("item obrigatório ausente sem dica: %+v", it)
		}
	}
}

func TestProbePythonUnknownModuleIsFalse(t *testing.T) {
	// Um módulo que não existe nunca pode aparecer como instalado.
	if _, ok := probePython("fabrica_modulo_que_nao_existe_xyz"); ok {
		t.Fatal("probePython achou um módulo inexistente")
	}
}
