//go:build windows

// A new installation, an upgrade and a fresh download ask for the language: a small window with the list, the current
// language marked.
package main

import (
	"syscall"
	"unsafe"
)

const (
	lbAddString, lbSetCurSel, lbGetCurSel = 0x0180, 0x0186, 0x0188
	lbnDblClk, lbsNotify                  = 2, 0x0001
	wsSysMenu, wsBorder, wsTabStop        = 0x00080000, 0x00800000, 0x00010000
	wsVScroll, bsDefault                  = 0x00200000, 0x0001
	idOK, idCancel, idList                = 1, 2, 3 // Enter and Escape send the first two
)

var isDialogMessage = user32.NewProc("IsDialogMessageW")

// askLanguage returns the chosen code; false: the window was closed. Without a window the proposed one is taken.
// It has to be called on the program's first thread.
func askLanguage(proposed string) (string, bool) {
	dpi := uintptr(96)
	if dpiForSystem.Find() == nil {
		dpi, _, _ = dpiForSystem.Call()
	}
	px := func(n int) uintptr { return uintptr(n) * dpi / 96 }
	var list uintptr
	chosen, ok := proposed, false
	take := func(wnd uintptr) {
		if i, _, _ := sendMessage.Call(list, lbGetCurSel, 0, 0); int(i) >= 0 && int(i) < len(languages) {
			chosen, ok = languages[i].code, true
			destroyWindow.Call(wnd)
		}
	}
	closed := false
	instance, _, _ := moduleHandle.Call(0)
	picture, _, _ := loadIcon.Call(instance, 1)
	class := wndClass{instance: instance, className: text("AVSwitchLanguage"), icon: picture, background: 15 + 1}
	class.proc = syscall.NewCallback(func(wnd, msg, wParam, lParam uintptr) uintptr {
		switch {
		case msg == wmCommand && (wParam&0xffff == idOK || wParam&0xffff == idList && wParam>>16&0xffff == lbnDblClk):
			take(wnd)
			return 0
		case msg == wmCommand && wParam&0xffff == idCancel:
			destroyWindow.Call(wnd)
			return 0
		case msg == wmDestroy:
			closed = true
			return 0
		}
		r, _, _ := defWindowProc.Call(wnd, msg, wParam, lParam)
		return r
	})
	class.size = uint32(unsafe.Sizeof(class))
	registerClass.Call(uintptr(unsafe.Pointer(&class)))
	wide, high := px(320), px(400)
	screenW, _, _ := systemMetrics.Call(0)
	screenH, _, _ := systemMetrics.Call(1)
	wnd, _, _ := createWindow.Call(wsExTopmost, ptr("AVSwitchLanguage"), ptr(title), wsCaption|wsSysMenu|wsVisible,
		(screenW-wide)/2, (screenH-high)/2, wide, high, 0, 0, instance, 0)
	if wnd == 0 {
		return proposed, true
	}
	heading := "Language"
	if found, has := translations[proposed]["Language"]; has && proposed != "en" {
		heading += " / " + found
	}
	line, _, _ := createWindow.Call(0, ptr("STATIC"), ptr(heading), wsChild|wsVisible, px(20), px(14), px(265), px(22), wnd, 0, instance, 0)
	list, _, _ = createWindow.Call(0, ptr("LISTBOX"), ptr(""), wsChild|wsVisible|wsBorder|wsTabStop|wsVScroll|lbsNotify,
		px(20), px(40), px(265), px(270), wnd, idList, instance, 0)
	button, _, _ := createWindow.Call(0, ptr("BUTTON"), ptr("OK"), wsChild|wsVisible|wsTabStop|bsDefault,
		px(185), px(318), px(100), px(30), wnd, idOK, instance, 0)
	height := -int32(px(15))
	font, _, _ := createFont.Call(uintptr(height), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, ptr("Segoe UI"))
	for _, control := range []uintptr{line, list, button} {
		sendMessage.Call(control, wmSetFont, font, 1)
	}
	for i, l := range languages {
		sendMessage.Call(list, lbAddString, 0, ptr(l.name))
		if l.code == proposed {
			sendMessage.Call(list, lbSetCurSel, uintptr(i), 0)
		}
	}
	setForeground.Call(wnd)
	setFocus.Call(list)
	var m message
	for !closed {
		r, _, _ := getMessage.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(r) <= 0 {
			break
		}
		if handled, _, _ := isDialogMessage.Call(wnd, uintptr(unsafe.Pointer(&m))); handled != 0 {
			continue
		}
		translate.Call(uintptr(unsafe.Pointer(&m)))
		dispatch.Call(uintptr(unsafe.Pointer(&m)))
	}
	return chosen, ok
}

var setFocus = user32.NewProc("SetFocus")
