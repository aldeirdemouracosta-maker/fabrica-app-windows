package ai

import "testing"

func TestPickModel(t *testing.T) {
	cases := []struct {
		ids  []string
		want string
	}{
		{[]string{"llm4decompile-cpu:latest", "qwen2.5-coder:7b"}, "qwen2.5-coder:7b"},
		{[]string{"nomic-embed-text:latest", "llama3.1:8b"}, "llama3.1:8b"},
		{[]string{"llm4decompile-cpu:latest"}, "llm4decompile-cpu:latest"}, // só tem ele
		{[]string{"modelo-a", "modelo-b"}, "modelo-a"},
	}
	for _, c := range cases {
		if got := PickModel(c.ids); got != c.want {
			t.Errorf("%v: %s, quero %s", c.ids, got, c.want)
		}
	}
}

func TestPickModelCloud(t *testing.T) {
	ids := []string{"text-embedding-3-large", "gpt-4o-mini-tts", "whisper-1", "gpt-4.1", "dall-e-3"}
	if got := PickModel(ids); got != "gpt-4.1" {
		t.Fatalf("escolheu %s", got)
	}
	if !isAnthropic("https://api.anthropic.com/v1") || isAnthropic("http://localhost:11434/v1") {
		t.Fatal("isAnthropic")
	}
}

func TestPickModelRecognizesChineseLocalCoders(t *testing.T) {
	for _, id := range []string{"glm-4.7-flash", "glm-4.6", "kimi-k2", "minimax-m2", "hermes-3-llama"} {
		if got := PickModel([]string{"llava-vision", id}); got != id {
			t.Fatalf("PickModel com %q escolheu %q", id, got)
		}
	}
}
