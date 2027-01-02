//go:build windows

// AVSwitch.exe: the icon next to the clock that starts, stops and restarts the portable app. It only runs the bundled
// Python (python\) with switch_overview.winapp; everything the app does is in there. Standard library only.
package main

import (
	"context"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

const (
	title   = "AV Switch Management System"
	project = "https://github.com/andy-d-70/av-switch-management"

	wmDestroy, wmCommand, wmEndSession  = 0x0002, 0x0111, 0x0016
	wmLButtonUp, wmRButtonUp, wmTray    = 0x0202, 0x0205, 0x8001
	nimAdd, nimModify, nimDelete        = 0, 1, 2
	mfString, mfGrayed, mfSeparator     = 0x0000, 0x0001, 0x0800
	idOpen, idToggle, idRestart, idQuit = 1, 2, 3, 4
	idInfo                              = 5
	idLanguage                          = 100 // + the place in languages
	mfChecked, mfPopup                  = 0x0008, 0x0010
	idYes, idNo                         = 6, 7
	createNewConsole, createNoWindow    = 0x00000010, 0x08000000
)

type notifyIcon struct {
	size             uint32
	wnd              uintptr
	id, flags, msg   uint32
	icon             uintptr
	tip              [128]uint16
	state, stateMask uint32
	info             [256]uint16
	version          uint32
	infoTitle        [64]uint16
	infoFlags        uint32
	guid             [16]byte
	balloonIcon      uintptr
}

var _ [976]byte = [unsafe.Sizeof(notifyIcon{})]byte{} // NOTIFYICONDATAW on 64-bit Windows

type wndClass struct {
	size, style                        uint32
	proc                               uintptr
	clsExtra, wndExtra                 int32
	instance, icon, cursor, background uintptr
	menuName, className                *uint16
	iconSm                             uintptr
}

type message struct {
	wnd            uintptr
	message        uint32
	wParam, lParam uintptr
	time           uint32
	x, y           int32
	private        uint32
}

var (
	user32   = syscall.NewLazyDLL("user32.dll")
	shell32  = syscall.NewLazyDLL("shell32.dll")
	kernel32 = syscall.NewLazyDLL("kernel32.dll")

	registerClass = user32.NewProc("RegisterClassExW")
	createWindow  = user32.NewProc("CreateWindowExW")
	defWindowProc = user32.NewProc("DefWindowProcW")
	getMessage    = user32.NewProc("GetMessageW")
	dispatch      = user32.NewProc("DispatchMessageW")
	postQuit      = user32.NewProc("PostQuitMessage")
	createMenu    = user32.NewProc("CreatePopupMenu")
	appendMenu    = user32.NewProc("AppendMenuW")
	trackMenu     = user32.NewProc("TrackPopupMenu")
	destroyMenu   = user32.NewProc("DestroyMenu")
	cursorPos     = user32.NewProc("GetCursorPos")
	setForeground = user32.NewProc("SetForegroundWindow")
	loadIcon      = user32.NewProc("LoadIconW")
	windowMessage = user32.NewProc("RegisterWindowMessageW")
	messageBox    = user32.NewProc("MessageBoxW")
	shellNotify   = shell32.NewProc("Shell_NotifyIconW")
	shellExecute  = shell32.NewProc("ShellExecuteW")
	createMutex   = kernel32.NewProc("CreateMutexW")
	findWindow    = user32.NewProc("FindWindowW")
	postMessage   = user32.NewProc("PostMessageW")
	moduleHandle  = kernel32.NewProc("GetModuleHandleW")
	windowProcess = user32.NewProc("GetWindowThreadProcessId")
	openProcess   = kernel32.NewProc("OpenProcess")
	closeHandle   = kernel32.NewProc("CloseHandle")
	imageName     = kernel32.NewProc("QueryFullProcessImageNameW")

	home            string
	icon            notifyIcon
	taskbarRestarts uintptr

	lock    sync.Mutex // one start or stop at a time
	stateMu sync.Mutex
	server  *exec.Cmd
	done    chan struct{}
)

func text(s string) *uint16 { p, _ := syscall.UTF16PtrFromString(s); return p }
func ptr(s string) uintptr  { return uintptr(unsafe.Pointer(text(s))) }

func url() string {
	port := "8443"
	if raw, err := os.ReadFile(filepath.Join(home, "data", "config.yaml")); err == nil {
		if m := regexp.MustCompile(`(?m)^\s+port:\s*(\d+)\s*$`).FindSubmatch(raw); m != nil {
			port = string(m[1])
		}
	}
	return "http://127.0.0.1:" + port + "/"
}

func open() { shellExecute.Call(0, ptr("open"), ptr(url()), 0, 0, 1) }

// info shows which version this is and where it comes from, and offers to open that page.
func info() {
	version := buildOf(home) // "version hash of the program's files"
	if number, hash, found := strings.Cut(version, " "); found {
		version = number + " (build " + hash + ")"
	}
	state := tr("stopped")
	if running() {
		state = tr("running at") + " " + url()
	}
	message := title + "\n" + tr("Version") + " " + version + "\n" + tr("Server") + " " + state + "\n\n" + tr("Licences") + ": app\\THIRD-PARTY-NOTICES.txt\n" + project +
		"\n\n" + tr("Open the project page?")
	if answer, _, _ := messageBox.Call(0, ptr(message), ptr(title), 0x10144); answer == idYes { // yes, no (preset); information
		shellExecute.Call(0, ptr("open"), ptr(project), 0, 0, 1)
	}
}

func fail(s string) { messageBox.Call(0, ptr(s), ptr(title), 0x10) }

// offerInstall asks, at the first start of a folder that has no data yet, whether to install or update in the user's
// fixed folder. true: nothing more to do here (the installed program was started, or the user cancelled).
func offerInstall() bool {
	local := os.Getenv("LOCALAPPDATA")
	if local == "" {
		return false
	}
	target := filepath.Join(local, "AVSwitch")
	if strings.EqualFold(filepath.Clean(home), target) {
		return false
	}
	if _, err := os.Stat(filepath.Join(home, "data")); err == nil {
		return false // already used from this folder
	}
	verb, lower := tr("Install"), tr("install")
	if _, err := os.Stat(filepath.Join(target, "app")); err == nil {
		verb, lower = tr("Update the installation"), tr("update the installation")
	}
	question := verb + " " + tr("in") + "\n" + target + " ?\n\n" + tr("Yes") + ": " + lower + " " + tr("there and start it. Settings and data there are kept.") +
		"\n" + tr("No") + ": " + tr("run from this folder, without installing.")
	switch answer, _, _ := messageBox.Call(0, ptr(question), ptr(title), 0x10023); answer { // yes, no, cancel; question mark; in front
	case idNo:
		return false
	case idYes:
	default:
		return true
	}
	var installErr, startErr error
	withProgress(func(say func(string), percent func(int)) {
		say(tr("Stopping the running version …"))
		quitRunning()
		if _, err := os.Stat(filepath.Join(target, "python", "python.exe")); err == nil {
			old := home
			home = target
			python("python.exe", createNoWindow, "--stop").Run() // a server whose icon is gone
			home = old
		}
		percent(5)
		for try := 0; try < 10; try++ { // Windows lets go of the files a moment after a program ends
			say(tr("Copying the program …"))
			installErr = install(home, target, func(done, total int64) {
				if total > 0 {
					percent(5 + int(80*done/total))
				}
				if done >= total {
					say(tr("Replacing the old version …"))
				}
			})
			if installErr == nil {
				break
			}
			time.Sleep(time.Second)
		}
		if installErr != nil {
			return
		}
		percent(90)
		say(tr("Creating the start menu entry …"))
		shortcut(filepath.Join(target, "AVSwitch.exe"))
		keepLanguage(target, buildOf(target))
		percent(93)
		say(tr("Starting …"))
		if startErr = exec.Command(filepath.Join(target, "AVSwitch.exe")).Start(); startErr == nil {
			waitUntilUp(target, percent)
		}
		percent(100)
	})
	if installErr != nil {
		fail(tr("Not installed, nothing was changed:") + "\n" + installErr.Error() + "\n\n" + tr("Close the running app and try again."))
	} else if startErr != nil {
		fail(tr("Installed, but not started:") + "\n" + startErr.Error())
	}
	return true
}

// waitUntilUp waits, a minute at most, until the started app answers. Not at a first installation: there the password
// window comes first.
func waitUntilUp(folder string, percent func(int)) {
	if _, err := os.Stat(filepath.Join(folder, "data", "htpasswd")); err != nil {
		return
	}
	old := home
	home = folder
	address := strings.Trim(strings.TrimPrefix(url(), "http://"), "/")
	home = old
	for try := 0; try < 120; try++ {
		if conn, err := net.DialTimeout("tcp", address, 200*time.Millisecond); err == nil {
			conn.Close()
			return
		}
		percent(93 + min(6, try/5))
		time.Sleep(500 * time.Millisecond)
	}
}

// exeOf is the program a window belongs to.
func exeOf(wnd uintptr) string {
	var pid uint32
	windowProcess.Call(wnd, uintptr(unsafe.Pointer(&pid)))
	process, _, _ := openProcess.Call(0x1000, 0, uintptr(pid)) // may only ask what it is
	if process == 0 {
		return ""
	}
	defer closeHandle.Call(process)
	path := make([]uint16, 1024)
	length := uint32(len(path))
	if ok, _, _ := imageName.Call(process, 0, uintptr(unsafe.Pointer(&path[0])), uintptr(unsafe.Pointer(&length))); ok == 0 {
		return ""
	}
	return syscall.UTF16ToString(path[:length])
}

// replaceOther offers to stop a different version that runs from another folder. true: it is stopped, go on here.
func replaceOther() bool {
	wnd, _, _ := findWindow.Call(ptr("AVSwitchLauncher"), 0)
	if wnd == 0 {
		return false
	}
	path := exeOf(wnd)
	if path == "" || strings.EqualFold(filepath.Dir(path), home) {
		return false
	}
	mine := buildOf(home)
	if mine == "" || mine == buildOf(filepath.Dir(path)) {
		return false
	}
	question := tr("Another version of the app is running, from") + "\n" + filepath.Dir(path) + "\n\n" + tr("Stop it and start this one?") + "\n" +
		tr("This one uses the data in its own folder:") + "\n" + filepath.Join(home, "data")
	if answer, _, _ := messageBox.Call(0, ptr(question), ptr(title), 0x10024); answer != idYes { // yes, no
		return false
	}
	quitRunning()
	if wnd, _, _ := findWindow.Call(ptr("AVSwitchLauncher"), 0); wnd != 0 {
		fail(tr("The running version did not stop. Quit it with its icon next to the clock."))
		return false
	}
	return true
}

// quitRunning asks a running icon to stop its app and leave, and waits for it.
func quitRunning() {
	for try := 0; try < 60; try++ {
		wnd, _, _ := findWindow.Call(ptr("AVSwitchLauncher"), 0)
		if wnd == 0 {
			return
		}
		if try%20 == 0 {
			postMessage.Call(wnd, wmCommand, idQuit, 0)
		}
		time.Sleep(500 * time.Millisecond)
	}
}

// shortcut puts the installed program into the start menu; the paths go in by the environment, never into the command.
func shortcut(exe string) {
	limit, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	cmd := exec.CommandContext(limit, filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe"),
		"-NoProfile", "-NonInteractive", "-Command",
		"$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) 'AV Switch.lnk'));"+
			"$s.TargetPath=$env:AVSWITCH_EXE;$s.WorkingDirectory=Split-Path $env:AVSWITCH_EXE;$s.Save()")
	cmd.Env = append(os.Environ(), "AVSWITCH_EXE="+exe)
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: createNoWindow}
	cmd.Run() // a missing shortcut is no reason to stop
}

// python runs the bundled interpreter on the app; flags decides about a console window.
func python(exe string, flags uint32, args ...string) *exec.Cmd {
	cmd := exec.Command(filepath.Join(home, "python", exe), append([]string{"-X", "utf8", "-m", "switch_overview.winapp"}, args...)...)
	cmd.Dir = home
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: flags}
	return cmd
}

func running() bool { stateMu.Lock(); defer stateMu.Unlock(); return server != nil }

func show(action uintptr) {
	state := tr("stopped")
	if running() {
		state = tr("running")
	}
	stateMu.Lock()
	defer stateMu.Unlock()
	icon.tip = [128]uint16{}
	tip, _ := syscall.UTF16FromString(title + " - " + state)
	copy(icon.tip[:127], tip)
	shellNotify.Call(action, uintptr(unsafe.Pointer(&icon)))
}

// start and stop are called with lock held.
func start(browser bool) {
	if running() {
		return
	}
	python("python.exe", createNoWindow, "--stop").Run() // one left over from before
	args := []string{}
	if !browser {
		args = append(args, "--no-browser")
	}
	cmd := python("pythonw.exe", 0, args...)
	if err := cmd.Start(); err != nil {
		fail(tr("The app could not be started:") + "\n" + err.Error())
		return
	}
	finished := make(chan struct{})
	stateMu.Lock()
	server, done = cmd, finished
	stateMu.Unlock()
	go func() {
		cmd.Wait() // a failed start says why by itself (winapp.tell)
		stateMu.Lock()
		if server == cmd {
			server = nil
		}
		stateMu.Unlock()
		close(finished)
		show(nimModify)
	}()
	show(nimModify)
}

func stop() {
	stateMu.Lock()
	cmd, finished := server, done
	stateMu.Unlock()
	if cmd == nil {
		return
	}
	python("python.exe", createNoWindow, "--stop").Run()
	select {
	case <-finished:
	case <-time.After(5 * time.Second):
		cmd.Process.Kill()
		<-finished
	}
}

// act runs away from the window's thread, so the icon keeps answering.
func act(f func()) {
	go func() {
		lock.Lock()
		defer lock.Unlock()
		f()
	}()
}

func menu(wnd uintptr) {
	m, _, _ := createMenu.Call()
	up := running()
	toggle, restart := tr("Start"), uintptr(mfGrayed)
	if up {
		toggle, restart = tr("Stop"), mfString
	}
	openFlags := uintptr(mfGrayed)
	if up {
		openFlags = mfString
	}
	appendMenu.Call(m, openFlags, idOpen, ptr(tr("Open")))
	appendMenu.Call(m, mfString, idToggle, ptr(toggle))
	appendMenu.Call(m, restart, idRestart, ptr(tr("Restart")))
	appendMenu.Call(m, mfSeparator, 0, 0)
	choice, _, _ := createMenu.Call() // the names of languages are not translated
	for i, l := range languages {
		flags := uintptr(mfString)
		if language(home) == l.code {
			flags |= mfChecked
		}
		appendMenu.Call(choice, flags, uintptr(idLanguage+i), ptr(l.name))
	}
	appendMenu.Call(m, mfPopup, choice, ptr(tr("Language")))
	appendMenu.Call(m, mfString, idInfo, ptr(tr("Info")))
	appendMenu.Call(m, mfString, idQuit, ptr(tr("Quit")))
	var at struct{ x, y int32 }
	cursorPos.Call(uintptr(unsafe.Pointer(&at)))
	setForeground.Call(wnd) // else the menu does not close on a click elsewhere
	trackMenu.Call(m, 0, uintptr(at.x), uintptr(at.y), 0, wnd, 0)
	destroyMenu.Call(m)
}

func proc(wnd, msg, wParam, lParam uintptr) uintptr {
	switch {
	case msg == wmTray && lParam == wmLButtonUp:
		if running() {
			open()
		} else {
			act(func() { start(true) })
		}
	case msg == wmTray && lParam == wmRButtonUp:
		menu(wnd)
	case msg == wmCommand:
		switch wParam & 0xffff {
		case idOpen:
			open()
		case idToggle:
			if running() {
				act(stop)
			} else {
				act(func() { start(false) })
			}
		case idRestart:
			act(func() { stop(); start(false) })
		case idInfo:
			go info()
		case idQuit:
			act(func() {
				stop()
				shellNotify.Call(nimDelete, uintptr(unsafe.Pointer(&icon)))
				os.Exit(0)
			})
		default:
			if i := int(wParam&0xffff) - idLanguage; i >= 0 && i < len(languages) {
				chooseLanguage(home, languages[i].code)
				show(nimModify)
			}
		}
	case msg == wmEndSession && wParam != 0: // signing out or shutting down
		lock.Lock()
		stop()
		lock.Unlock()
	case msg == wmDestroy:
		postQuit.Call(0)
	case taskbarRestarts != 0 && msg == taskbarRestarts: // the Explorer restarted and forgot the icons
		show(nimAdd)
	default:
		r, _, _ := defWindowProc.Call(wnd, msg, wParam, lParam)
		return r
	}
	return 0
}

func main() {
	runtime.LockOSThread()
	self, err := os.Executable()
	if err != nil {
		fail(err.Error())
		return
	}
	home = filepath.Dir(self)
	installed := ""
	if local := os.Getenv("LOCALAPPDATA"); local != "" {
		installed = filepath.Join(local, "AVSwitch")
	}
	build := buildOf(home)
	if ask, used := askFirst(home, installed, build); ask {
		proposed := language(home)
		code, ok := askLanguage(proposed)
		switch {
		case ok:
			picked = code
		case used:
			picked = proposed // an upgrade goes on in the language it had
		default:
			return // a new installation, closed: nothing was done, asked again next time
		}
	}
	if offerInstall() {
		return
	}
	keepLanguage(home, build) // only now: a data folder says that this folder is in use
	picked = ""               // from here on the file counts: the menu changes it
	// a second start (the icon pinned to the taskbar) only shows the app
	_, _, busy := createMutex.Call(0, 0, ptr(`Local\AVSwitchLauncher`))
	if busy == syscall.ERROR_ALREADY_EXISTS && !replaceOther() {
		open()
		return
	}
	password := filepath.Join(home, "data", "htpasswd")
	if _, err := os.Stat(password); err != nil {
		python("python.exe", createNewConsole, "--setup").Run() // the only window: the first password
		if _, err := os.Stat(password); err != nil {
			return
		}
	}

	instance, _, _ := moduleHandle.Call(0)
	picture, _, _ := loadIcon.Call(instance, 1)
	class := wndClass{proc: syscall.NewCallback(proc), instance: instance, className: text("AVSwitchLauncher"), icon: picture}
	class.size = uint32(unsafe.Sizeof(class))
	registerClass.Call(uintptr(unsafe.Pointer(&class)))
	taskbarRestarts, _, _ = windowMessage.Call(ptr("TaskbarCreated"))
	// a hidden top-level window: it gets the taskbar and sign-out messages
	wnd, _, _ := createWindow.Call(0, ptr("AVSwitchLauncher"), ptr(title), 0, 0, 0, 0, 0, 0, 0, instance, 0)
	if wnd == 0 {
		fail(tr("The launcher could not create its window."))
		return
	}
	icon = notifyIcon{wnd: wnd, id: 1, flags: 1 | 2 | 4, msg: wmTray, icon: picture} // message, icon, tip
	icon.size = uint32(unsafe.Sizeof(icon))
	show(nimAdd)
	act(func() { start(true) })

	var m message
	for {
		r, _, _ := getMessage.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(r) <= 0 {
			return
		}
		dispatch.Call(uintptr(unsafe.Pointer(&m)))
	}
}
