//go:build windows

// The small window shown while installing or updating: what is being done, and how far it is.
package main

import (
	"syscall"
	"unsafe"
)

const (
	wmClose, wmSetFont, wmDone = 0x0010, 0x0030, 0x8002
	pbmSetPos, pbsSmooth       = 0x0402, 0x0001
	wsCaption, wsVisible       = 0x00C00000, 0x10000000
	wsChild, wsExTopmost       = 0x40000000, 0x00000008
)

var (
	comctl32      = syscall.NewLazyDLL("comctl32.dll")
	gdi32         = syscall.NewLazyDLL("gdi32.dll")
	initControls  = comctl32.NewProc("InitCommonControlsEx")
	createFont    = gdi32.NewProc("CreateFontW")
	sendMessage   = user32.NewProc("SendMessageW")
	setText       = user32.NewProc("SetWindowTextW")
	destroyWindow = user32.NewProc("DestroyWindow")
	systemMetrics = user32.NewProc("GetSystemMetrics")
	dpiForSystem  = user32.NewProc("GetDpiForSystem") // Windows 10 and later
	translate     = user32.NewProc("TranslateMessage")
)

func init() {
	languageID := syscall.NewLazyDLL("kernel32.dll").NewProc("GetUserDefaultUILanguage")
	systemLanguage = func() string {
		id, _, _ := languageID.Call()
		return windowsLanguage(uint16(id))
	}
}

func progressProc(wnd, msg, wParam, lParam uintptr) uintptr {
	switch msg {
	case wmClose: // copying is not interrupted
		return 0
	case wmDone:
		destroyWindow.Call(wnd)
		postQuit.Call(0)
		return 0
	}
	r, _, _ := defWindowProc.Call(wnd, msg, wParam, lParam)
	return r
}

// withProgress runs work beside a window that shows its steps. Without a window the work is done all the same.
// It has to be called on the program's first thread.
func withProgress(work func(say func(string), percent func(int))) {
	dpi := uintptr(96)
	if dpiForSystem.Find() == nil {
		dpi, _, _ = dpiForSystem.Call()
	}
	px := func(n int) uintptr { return uintptr(n) * dpi / 96 }
	controls := struct{ size, classes uint32 }{8, 0x20} // the progress bar
	initControls.Call(uintptr(unsafe.Pointer(&controls)))
	instance, _, _ := moduleHandle.Call(0)
	picture, _, _ := loadIcon.Call(instance, 1)
	class := wndClass{proc: syscall.NewCallback(progressProc), instance: instance, className: text("AVSwitchProgress"),
		icon: picture, background: 15 + 1} // the colour of dialogs
	class.size = uint32(unsafe.Sizeof(class))
	registerClass.Call(uintptr(unsafe.Pointer(&class)))
	wide, high := px(460), px(150)
	screenW, _, _ := systemMetrics.Call(0)
	screenH, _, _ := systemMetrics.Call(1)
	wnd, _, _ := createWindow.Call(wsExTopmost, ptr("AVSwitchProgress"), ptr(title), wsCaption|wsVisible,
		(screenW-wide)/2, (screenH-high)/2, wide, high, 0, 0, instance, 0)
	if wnd == 0 {
		work(func(string) {}, func(int) {})
		return
	}
	line, _, _ := createWindow.Call(0, ptr("STATIC"), ptr(""), wsChild|wsVisible, px(20), px(18), px(405), px(24), wnd, 0, instance, 0)
	bar, _, _ := createWindow.Call(0, ptr("msctls_progress32"), ptr(""), wsChild|wsVisible|pbsSmooth,
		px(20), px(52), px(405), px(22), wnd, 0, instance, 0)
	height := -int32(px(15))
	font, _, _ := createFont.Call(uintptr(height), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, ptr("Segoe UI"))
	sendMessage.Call(line, wmSetFont, font, 1)
	go func() {
		work(func(s string) { setText.Call(line, ptr(s)) }, func(n int) { sendMessage.Call(bar, pbmSetPos, uintptr(n), 0) })
		postMessage.Call(wnd, wmDone, 0, 0)
	}()
	var m message
	for {
		r, _, _ := getMessage.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(r) <= 0 {
			return
		}
		translate.Call(uintptr(unsafe.Pointer(&m)))
		dispatch.Call(uintptr(unsafe.Pointer(&m)))
	}
}
