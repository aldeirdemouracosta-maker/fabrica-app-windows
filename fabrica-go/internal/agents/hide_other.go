//go:build !windows

package agents

import "os/exec"

func hideConsole(*exec.Cmd) {}
