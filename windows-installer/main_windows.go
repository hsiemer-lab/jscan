// Windows installer for the bundled Hallenradar application.
package main

import (
	"archive/zip"
	"bytes"
	_ "embed"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"unsafe"
)

//go:embed payload.zip
var payload []byte

const appName = "Junckers Hallenradar"

var user32 = syscall.NewLazyDLL("user32.dll")
var messageBox = user32.NewProc("MessageBoxW")

func message(text string, flags uintptr) uintptr {
	body, _ := syscall.UTF16PtrFromString(text)
	title, _ := syscall.UTF16PtrFromString(appName + " · Setup")
	result, _, _ := messageBox.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), flags)
	return result
}

func extract(dir string) error {
	archive, err := zip.NewReader(bytes.NewReader(payload), int64(len(payload)))
	if err != nil {
		return err
	}
	for _, entry := range archive.File {
		name := filepath.FromSlash(entry.Name)
		if !filepath.IsLocal(name) || !entry.Mode().IsRegular() {
			return fmt.Errorf("Ungültiger Paketpfad: %s", entry.Name)
		}
		target := filepath.Join(dir, name)
		if err := os.MkdirAll(filepath.Dir(target), 0755); err != nil {
			return err
		}
		if err := writeEntry(entry, target); err != nil {
			return err
		}
	}
	return nil
}

func writeEntry(entry *zip.File, target string) error {
	input, err := entry.Open()
	if err != nil {
		return err
	}
	defer input.Close()
	output, err := os.OpenFile(target, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0644)
	if err != nil {
		return err
	}
	_, copyErr := io.Copy(output, input)
	return errors.Join(copyErr, output.Close())
}

func checkRuntime(dir string) error {
	check := exec.Command(filepath.Join(dir, "runtime", "python.exe"), "-I", "-B", "-c",
		"import tkinter, sqlite3, openpyxl, win32ctypes, keyring.backends.Windows; from zoneinfo import ZoneInfo; tkinter.Tcl(); ZoneInfo('Europe/Berlin')")
	check.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	output, err := check.CombinedOutput()
	if err != nil {
		return fmt.Errorf("Die mitgelieferte Laufzeit konnte nicht gestartet werden (%v).\n%s", err, output)
	}
	return nil
}

func install(base string) error {
	if err := os.MkdirAll(base, 0755); err != nil {
		return err
	}
	staging, err := os.MkdirTemp(base, "Setup-")
	if err != nil {
		return err
	}
	keepStaging := false
	defer func() {
		if !keepStaging {
			os.RemoveAll(staging)
		}
	}()
	program := filepath.Join(base, "Programm")
	next := filepath.Join(staging, "Neu")
	if err := extract(next); err != nil {
		return err
	}
	if err := checkRuntime(next); err != nil {
		return err
	}
	old := filepath.Join(staging, "Alt")
	_, err = os.Stat(program)
	hadPrevious := err == nil
	if hadPrevious {
		if err := os.Rename(program, old); err != nil {
			return fmt.Errorf("Schließe Hallenradar und starte das Setup erneut.\n%w", err)
		}
	} else if !os.IsNotExist(err) {
		return err
	}
	if err := os.Rename(next, program); err != nil {
		if hadPrevious {
			if restoreErr := os.Rename(old, program); restoreErr != nil {
				// Keep the previous files available if Windows blocks the rollback.
				keepStaging = true
				return fmt.Errorf("Aktualisierung fehlgeschlagen. Die frühere Version liegt in %s.\n%w", old, restoreErr)
			}
		}
		return err
	}
	return nil
}

func appArguments(base string) []string {
	return []string{
		"-E", "-s", "-B", filepath.Join(base, "Programm", "app", "hallenradar.py"),
		"--fenster", "--ordner", filepath.Join(base, "hallenradar-daten"),
	}
}

func pythonw(base string) string {
	return filepath.Join(base, "Programm", "runtime", "pythonw.exe")
}

func createShortcuts(base string) error {
	const script = `
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
foreach ($location in @('DesktopDirectory', 'Programs')) {
    $folder = [Environment]::GetFolderPath($location)
    if (-not $folder) { continue }
    $link = $shell.CreateShortcut((Join-Path $folder 'Junckers Hallenradar.lnk'))
    $link.TargetPath = $env:HALLENRADAR_INSTALL_PYTHON
    $link.Arguments = $env:HALLENRADAR_INSTALL_ARGS
    $link.WorkingDirectory = $env:HALLENRADAR_INSTALL_DIR
    $link.IconLocation = $env:HALLENRADAR_INSTALL_ICON + ',0'
    $link.Description = 'Junckers Hallenradar'
    $link.Save()
}
`
	powershell := filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
	command := exec.Command(powershell, "-NoProfile", "-NonInteractive", "-Command", script)
	command.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	arguments := appArguments(base)
	for i, argument := range arguments {
		arguments[i] = syscall.EscapeArg(argument)
	}
	command.Env = append(os.Environ(),
		"HALLENRADAR_INSTALL_PYTHON="+pythonw(base),
		"HALLENRADAR_INSTALL_ARGS="+strings.Join(arguments, " "),
		"HALLENRADAR_INSTALL_DIR="+base,
		"HALLENRADAR_INSTALL_ICON="+filepath.Join(base, "Programm", "app", "icons", appName+".ico"),
	)
	_, err := command.CombinedOutput()
	return err
}

func main() {
	base := os.Getenv("LOCALAPPDATA")
	if !filepath.IsAbs(base) {
		message("Der lokale Windows-Anwendungsordner konnte nicht ermittelt werden.", 0x10)
		return
	}
	base = filepath.Join(base, appName)
	if message("Junckers Hallenradar 2.1 installieren?\n\nSchließe vorher eine geöffnete Hallenradar-App.\nDie Installation erfolgt für dieses Windows-Konto.", 0x24) != 6 {
		return
	}
	if err := install(base); err != nil {
		message("Installation fehlgeschlagen.\n\n"+err.Error(), 0x10)
		return
	}
	if err := createShortcuts(base); err != nil {
		message("Hallenradar ist installiert. Windows konnte die Verknüpfungen nicht anlegen.\n\nInstallationsordner:\n"+base, 0x30)
	}
	app := exec.Command(pythonw(base), appArguments(base)...)
	app.Dir = base
	if err := app.Start(); err != nil {
		message("Hallenradar ist installiert. Das Programm konnte nicht gestartet werden.\n\n"+err.Error(), 0x30)
	}
}
