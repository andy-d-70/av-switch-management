"""The one look of every mail: the logo, heading and subtitle of the login page over the message, as
plain text and HTML. No pictures and nothing from outside, so it shows the same everywhere.
Everything that goes into the HTML is escaped; only addresses this program wrote become links."""
from __future__ import annotations

import html
import re
import time
from typing import Any, Sequence

BAR, ACCENT, INK, MUTED, LINE, PAGE = "#172033", "#6d4bd8", "#1f2328", "#6a737d", "#e1e4e8", "#eef0f3"
LOGO = ("#7c5cff", "#2a9d8f", "#e9c46a", "#e76f51")
HEADING, SUBTITLE = "AV Switch Management System", "AV Switch Management System"

TEXTS = {
    "en": {"open": "Open in the app", "auto": "Automatic mail, do not reply", "From": "From", "About": "About", "Sent": "Sent",
           "Switch": "Switch", "Site": "Site", "Time": "Time", "Given": "Given",
           "request": "Request #{}", "report": "Report #{}", "messages": "{} new messages", "more": "and {} more",
           "announce": "Announcement", "offline": "Switch stopped answering", "online": "Switch answers again",
           "restart": "Switch restarted", "hardware": "Hardware problem", "port": "Port", "baseline": "Differs from the baseline", "discovered": "New switch found",
           "server": "This server", "test": "A test: this is where your alerts arrive.",
           "open_": "Waiting", "accepted": "Accepted, being worked on", "approved": "Approved", "denied": "Denied",
           "done": "Done", "sent": "Sent to the project",
           "site": "Access to a site", "vlan": "A VLAN", "ports": "Ports on a switch", "right": "A right on a site",
           "feature": "Vendors or Inventory", "otp": "Reset of the one-time password", "other": "Something else",
           "bug": "Bug", "featurereport": "Missing feature"},
    "de": {"open": "In der App öffnen", "auto": "Automatische Nachricht, bitte nicht antworten", "From": "Von", "About": "Betrifft",
           "Sent": "Gesendet", "Switch": "Switch", "Site": "Standort", "Time": "Zeit", "Given": "Erteilt",
           "request": "Anfrage #{}", "report": "Meldung #{}", "messages": "{} neue Nachrichten", "more": "und {} weitere",
           "announce": "Mitteilung", "offline": "Switch antwortet nicht mehr", "online": "Switch antwortet wieder",
           "restart": "Switch wurde neu gestartet", "hardware": "Hardwareproblem", "port": "Port", "baseline": "Weicht von der Vorgabe ab",
           "discovered": "Neuer Switch gefunden", "server": "Dieser Server",
           "test": "Ein Test: hier kommen Ihre Meldungen an.",
           "open_": "Wartet", "accepted": "Angenommen, in Arbeit", "approved": "Genehmigt", "denied": "Abgelehnt",
           "done": "Erledigt", "sent": "An das Projekt gesendet",
           "site": "Zugang zu einem Standort", "vlan": "Ein VLAN", "ports": "Ports an einem Switch",
           "right": "Ein Recht an einem Standort", "feature": "Hersteller oder Inventar",
           "otp": "Einmalpasswort zurücksetzen", "other": "Etwas anderes",
           "bug": "Fehler", "featurereport": "Fehlende Funktion"},
    "es": {"open": "Abrir en la app", "auto": "Mensaje automático, no responda", "From": "De",
           "About": "Asunto", "Sent": "Enviado", "Switch": "Switch",
           "Site": "Sitio", "Time": "Hora", "Given": "Concedido",
           "request": "Solicitud #{}", "report": "Informe #{}", "messages": "{} mensajes nuevos",
           "more": "y {} más", "announce": "Anuncio", "offline": "El switch ha dejado de responder",
           "online": "El switch vuelve a responder", "restart": "Switch reiniciado", "hardware": "Problema de hardware",
           "port": "Puerto", "baseline": "Difiere de la baseline", "discovered": "Switch nuevo encontrado",
           "server": "Este servidor", "test": "Una prueba: aquí llegan sus avisos.", "open_": "Esperando",
           "accepted": "Aceptada, en curso", "approved": "Aprobada", "denied": "Denegada",
           "done": "Hecha", "sent": "Enviado al proyecto", "site": "Acceso a un sitio",
           "vlan": "Una VLAN", "ports": "Puertos de un switch", "right": "Un derecho en un sitio",
           "feature": "Fabricantes o Inventario", "otp": "Restablecer la contraseña de un solo uso", "other": "Otra cosa",
           "bug": "Fallo", "featurereport": "Función que falta"},
    "it": {"open": "Apri nell'app", "auto": "Messaggio automatico, non rispondere", "From": "Da",
           "About": "Oggetto", "Sent": "Inviato", "Switch": "Switch",
           "Site": "Sito", "Time": "Ora", "Given": "Concesso",
           "request": "Richiesta #{}", "report": "Segnalazione #{}", "messages": "{} nuovi messaggi",
           "more": "e altri {}", "announce": "Annuncio", "offline": "Lo switch ha smesso di rispondere",
           "online": "Lo switch risponde di nuovo", "restart": "Switch riavviato", "hardware": "Problema hardware",
           "port": "Porta", "baseline": "Differisce dalla baseline", "discovered": "Trovato un nuovo switch",
           "server": "Questo server", "test": "Una prova: qui arrivano i tuoi avvisi.", "open_": "In attesa",
           "accepted": "Accettata, in lavorazione", "approved": "Approvata", "denied": "Rifiutata",
           "done": "Fatta", "sent": "Inviata al progetto", "site": "Accesso a un sito",
           "vlan": "Una VLAN", "ports": "Porte su uno switch", "right": "Un diritto su un sito",
           "feature": "Produttori o Inventario", "otp": "Reimpostazione della password monouso", "other": "Qualcos'altro",
           "bug": "Bug", "featurereport": "Funzione mancante"},
    "pt-BR": {"open": "Abrir no aplicativo", "auto": "Mensagem automática, não responda", "From": "De",
           "About": "Assunto", "Sent": "Enviado", "Switch": "Switch",
           "Site": "Site", "Time": "Hora", "Given": "Concedido",
           "request": "Solicitação #{}", "report": "Relatório #{}", "messages": "{} mensagens novas",
           "more": "e mais {}", "announce": "Comunicado", "offline": "O switch parou de responder",
           "online": "O switch voltou a responder", "restart": "Switch reiniciado", "hardware": "Problema de hardware",
           "port": "Porta", "baseline": "Difere da baseline", "discovered": "Novo switch encontrado",
           "server": "Este servidor", "test": "Um teste: é aqui que chegam os seus alertas.", "open_": "Aguardando",
           "accepted": "Aceita, em andamento", "approved": "Aprovada", "denied": "Negada",
           "done": "Concluída", "sent": "Enviado ao projeto", "site": "Acesso a um site",
           "vlan": "Uma VLAN", "ports": "Portas de um switch", "right": "Um direito em um site",
           "feature": "Fabricantes ou Inventário", "otp": "Redefinição da senha de uso único", "other": "Outra coisa",
           "bug": "Bug", "featurereport": "Recurso ausente"},
    "pt-PT": {"open": "Abrir na aplicação", "auto": "Mensagem automática, não responda", "From": "De",
           "About": "Assunto", "Sent": "Enviado", "Switch": "Switch",
           "Site": "Site", "Time": "Hora", "Given": "Concedido",
           "request": "Pedido #{}", "report": "Relatório #{}", "messages": "{} mensagens novas",
           "more": "e mais {}", "announce": "Comunicado", "offline": "O switch deixou de responder",
           "online": "O switch voltou a responder", "restart": "Switch reiniciado", "hardware": "Problema de hardware",
           "port": "Porta", "baseline": "Difere da baseline", "discovered": "Novo switch encontrado",
           "server": "Este servidor", "test": "Um teste: é aqui que chegam os seus alertas.", "open_": "A aguardar",
           "accepted": "Aceite, em curso", "approved": "Aprovado", "denied": "Recusado",
           "done": "Concluído", "sent": "Enviado ao projeto", "site": "Acesso a um site",
           "vlan": "Uma VLAN", "ports": "Portas de um switch", "right": "Um direito num site",
           "feature": "Fabricantes ou Inventário", "otp": "Reposição da palavra-passe de utilização única", "other": "Outra coisa",
           "bug": "Erro", "featurereport": "Funcionalidade em falta"},
    "zh-CN": {"open": "在应用中打开", "auto": "自动邮件，请勿回复", "From": "发件人",
           "About": "事项", "Sent": "发送时间", "Switch": "交换机",
           "Site": "站点", "Time": "时间", "Given": "已授予",
           "request": "请求 #{}", "report": "报告 #{}", "messages": "{} 条新消息",
           "more": "另有 {} 条", "announce": "公告", "offline": "交换机停止应答",
           "online": "交换机恢复应答", "restart": "交换机已重启", "hardware": "硬件问题",
           "port": "端口", "baseline": "与基线不一致", "discovered": "发现新交换机",
           "server": "本服务器", "test": "测试：您的告警会发送到这里。", "open_": "等待中",
           "accepted": "已接受，处理中", "approved": "已批准", "denied": "已拒绝",
           "done": "已完成", "sent": "已发送给项目方", "site": "访问站点",
           "vlan": "VLAN", "ports": "交换机端口", "right": "站点权限",
           "feature": "厂商或清单", "otp": "重置一次性密码", "other": "其他事项",
           "bug": "缺陷", "featurereport": "缺少功能"},
    "fr": {"open": "Ouvrir dans l'application", "auto": "Message automatique, ne pas répondre", "From": "De",
           "About": "Objet", "Sent": "Envoyé", "Switch": "Switch",
           "Site": "Site", "Time": "Heure", "Given": "Accordé",
           "request": "Demande n° {}", "report": "Signalement n° {}", "messages": "{} nouveaux messages",
           "more": "et {} de plus", "announce": "Annonce", "offline": "Le switch ne répond plus",
           "online": "Le switch répond à nouveau", "restart": "Switch redémarré", "hardware": "Problème matériel",
           "port": "Port", "baseline": "Diffère de la référence", "discovered": "Nouveau switch trouvé",
           "server": "Ce serveur", "test": "Un test : vos alertes arrivent ici.", "open_": "En attente",
           "accepted": "Acceptée, en cours", "approved": "Approuvée", "denied": "Refusée",
           "done": "Terminée", "sent": "Envoyé au projet", "site": "Accès à un site",
           "vlan": "Un VLAN", "ports": "Ports d'un switch", "right": "Un droit sur un site",
           "feature": "Fabricants ou Inventaire", "otp": "Réinitialisation du mot de passe à usage unique", "other": "Autre chose",
           "bug": "Bogue", "featurereport": "Fonction manquante"},
    "vi": {"open": "Mở trong ứng dụng", "auto": "Thư tự động, vui lòng không trả lời", "From": "Từ",
           "About": "Về việc", "Sent": "Đã gửi", "Switch": "Switch",
           "Site": "Địa điểm", "Time": "Thời gian", "Given": "Đã cấp",
           "request": "Yêu cầu #{}", "report": "Báo cáo #{}", "messages": "{} tin nhắn mới",
           "more": "và {} mục nữa", "announce": "Thông báo", "offline": "Switch ngừng phản hồi",
           "online": "Switch đã phản hồi lại", "restart": "Switch đã khởi động lại", "hardware": "Sự cố phần cứng",
           "port": "Cổng", "baseline": "Khác với baseline", "discovered": "Tìm thấy switch mới",
           "server": "Máy chủ này", "test": "Thử nghiệm: cảnh báo của bạn sẽ đến đây.", "open_": "Đang chờ",
           "accepted": "Đã nhận, đang xử lý", "approved": "Đã duyệt", "denied": "Bị từ chối",
           "done": "Đã xong", "sent": "Đã gửi đến dự án", "site": "Quyền truy cập một địa điểm",
           "vlan": "Một VLAN", "ports": "Các cổng trên một switch", "right": "Một quyền trên một địa điểm",
           "feature": "Nhà cung cấp hoặc Kiểm kê", "otp": "Đặt lại mật khẩu dùng một lần", "other": "Việc khác",
           "bug": "Lỗi", "featurereport": "Thiếu tính năng"},
    "nl": {"open": "Openen in de app", "auto": "Automatische mail, niet beantwoorden", "From": "Van",
           "About": "Betreft", "Sent": "Verzonden", "Switch": "Switch",
           "Site": "Locatie", "Time": "Tijd", "Given": "Toegekend",
           "request": "Aanvraag #{}", "report": "Melding #{}", "messages": "{} nieuwe berichten",
           "more": "en nog {}", "announce": "Mededeling", "offline": "Switch antwoordt niet meer",
           "online": "Switch antwoordt weer", "restart": "Switch herstart", "hardware": "Hardwareprobleem",
           "port": "Poort", "baseline": "Wijkt af van de baseline", "discovered": "Nieuwe switch gevonden",
           "server": "Deze server", "test": "Een test: hier komen uw meldingen aan.", "open_": "Wachtend",
           "accepted": "Aangenomen, in behandeling", "approved": "Goedgekeurd", "denied": "Afgewezen",
           "done": "Klaar", "sent": "Naar het project gestuurd", "site": "Toegang tot een locatie",
           "vlan": "Een VLAN", "ports": "Poorten op een switch", "right": "Een recht op een locatie",
           "feature": "Leveranciers of Inventaris", "otp": "Herstel van het eenmalige wachtwoord", "other": "Iets anders",
           "bug": "Bug", "featurereport": "Ontbrekende functie"},
    "pl": {"open": "Otwórz w aplikacji", "auto": "Wiadomość automatyczna, nie odpowiadaj", "From": "Od",
           "About": "Dotyczy", "Sent": "Wysłano", "Switch": "Switch",
           "Site": "Lokalizacja", "Time": "Czas", "Given": "Przyznano",
           "request": "Prośba nr {}", "report": "Zgłoszenie nr {}", "messages": "Nowe wiadomości: {}",
           "more": "i jeszcze {}", "announce": "Ogłoszenie", "offline": "Switch przestał odpowiadać",
           "online": "Switch znów odpowiada", "restart": "Switch uruchomiony ponownie", "hardware": "Problem sprzętowy",
           "port": "Port", "baseline": "Różni się od wzorca", "discovered": "Znaleziono nowy switch",
           "server": "Ten serwer", "test": "Test: tutaj będą przychodzić alerty.", "open_": "Oczekuje",
           "accepted": "Przyjęta, w realizacji", "approved": "Zatwierdzona", "denied": "Odrzucona",
           "done": "Wykonana", "sent": "Wysłano do projektu", "site": "Dostęp do lokalizacji",
           "vlan": "VLAN", "ports": "Porty switcha", "right": "Uprawnienie w lokalizacji",
           "feature": "Dostawcy lub Inwentarz", "otp": "Reset hasła jednorazowego", "other": "Coś innego",
           "bug": "Błąd", "featurereport": "Brakująca funkcja"},
    "ja": {"open": "アプリで開く", "auto": "自動送信メールです。返信しないでください", "From": "差出人",
           "About": "件名", "Sent": "送信日時", "Switch": "スイッチ",
           "Site": "サイト", "Time": "時刻", "Given": "付与済み",
           "request": "リクエスト #{}", "report": "報告 #{}", "messages": "新しいメッセージ {} 件",
           "more": "他 {} 件", "announce": "お知らせ", "offline": "スイッチが応答しなくなりました",
           "online": "スイッチが再び応答しています", "restart": "スイッチが再起動しました", "hardware": "ハードウェアの問題",
           "port": "ポート", "baseline": "基準線と異なります", "discovered": "新しいスイッチを検出",
           "server": "このサーバー", "test": "テスト：アラートはここに届きます。", "open_": "待機中",
           "accepted": "受付済み、対応中", "approved": "承認済み", "denied": "却下",
           "done": "完了", "sent": "プロジェクトに送信済み", "site": "サイトへのアクセス",
           "vlan": "VLAN", "ports": "スイッチのポート", "right": "サイトの権限",
           "feature": "ベンダーまたは資産一覧", "otp": "ワンタイムパスワードのリセット", "other": "その他",
           "bug": "不具合", "featurereport": "不足している機能"},
    "ko": {"open": "앱에서 열기", "auto": "자동 발송 메일입니다. 회신하지 마세요", "From": "보낸 사람",
           "About": "제목", "Sent": "보낸 시각", "Switch": "스위치",
           "Site": "사이트", "Time": "시각", "Given": "부여됨",
           "request": "요청 #{}", "report": "보고 #{}", "messages": "새 메시지 {}개",
           "more": "외 {}건", "announce": "공지", "offline": "스위치가 응답을 멈춤",
           "online": "스위치가 다시 응답", "restart": "스위치가 재시작됨", "hardware": "하드웨어 문제",
           "port": "포트", "baseline": "기준선과 다름", "discovered": "새 스위치를 찾음",
           "server": "이 서버", "test": "테스트: 알림이 여기로 도착합니다.", "open_": "대기 중",
           "accepted": "수락됨, 처리 중", "approved": "승인됨", "denied": "거부됨",
           "done": "완료", "sent": "프로젝트에 보냄", "site": "사이트 접근",
           "vlan": "VLAN", "ports": "스위치의 포트", "right": "사이트의 권한",
           "feature": "공급업체 또는 자산 목록", "otp": "일회용 비밀번호 초기화", "other": "기타",
           "bug": "버그", "featurereport": "없는 기능"},
}


class Text(str):
    """The plain text of a mail that brings its HTML form along (mail.send)."""
    html: str = ""
    thread: str = ""        # mails with the same value belong together


def word(lang: str, key: str, *values: Any) -> str:
    return TEXTS.get(lang, TEXTS["en"]).get(key, TEXTS["en"].get(key, key)).format(*values)


def when(at: float) -> str:
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(at))


def subject(text: str) -> str:
    return " ".join(f"[AV Switch] {text}".split())[:200]


def _esc(text: str) -> str:
    return html.escape(text).replace("\n", "<br>")


def _linked(text: str) -> str:
    return re.sub(r"(https://[^\s<]+)", rf'<a href="\1" style="color:{ACCENT}">\1</a>', _esc(text))


def letter(brand: Sequence[str], lang: str, blocks: Sequence[dict[str, Any]], link: str = "", thread: str = "") -> Text:
    """blocks: {"title", "facts": [(label, value)], "thread": [(who, at, text, more)], "quote", "text"},
    each part optional. "text" is this program's own wording (its links work), the rest is as written."""
    heading, subtitle = brand
    plain: list[str] = []
    body: list[str] = []
    for block in blocks:
        if title := block.get("title"):
            plain.append(title.upper())
            body.append(f'<p style="margin:0 0 10px;font-size:16px;font-weight:bold">{_esc(title)}</p>')
        if facts := [(k, v) for k, v in block.get("facts", ()) if v]:
            plain += [f"{k}: {v}" for k, v in facts]
            rows = "".join(f'<tr><td style="padding:1px 16px 1px 0;color:{MUTED}">{_esc(k)}</td><td>{_esc(v)}</td></tr>'
                           for k, v in facts)
            body.append(f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 0 12px">{rows}</table>')
        for depth, (who, at, said, more) in enumerate(block.get("thread", ())):
            pad = "    " * depth
            plain += ["", f"{pad}{who} · {when(at)}", *(f"{pad}> {line}" for line in said.split("\n")),
                      *([f"{pad}{more}"] if more else [])]
            body.append(f'<div style="margin:0 0 12px {24 * depth}px"><div style="color:{MUTED};font-size:12px">'
                        f'{_esc(who)} · {when(at)}</div><div style="border-left:3px solid {ACCENT};padding:2px 0 2px 10px">'
                        f'{_esc(said) or "&nbsp;"}</div>' + (f'<div style="padding:2px 0 0 13px">{_esc(more)}</div>' if more else "")
                        + "</div>")
        if quote := block.get("quote"):
            plain += ["", *(f"> {line}" for line in quote.split("\n"))]
            body.append(f'<div style="margin:0 0 12px;border-left:3px solid {ACCENT};padding:2px 0 2px 10px">{_esc(quote)}</div>')
        if said := block.get("text"):
            plain.append(said)
            body.append(f'<p style="margin:0 0 12px">{_linked(said)}</p>')
        plain.append("")
    button = ""
    if link:
        plain.append(f"{word(lang, 'open')}: {link}")
        button = (f'<p style="margin:16px 0 0"><a href="{html.escape(link)}" style="display:inline-block;background:{ACCENT};'
                  f'color:#ffffff;text-decoration:none;padding:9px 18px;border-radius:6px">{_esc(word(lang, "open"))}</a></p>')
    plain += ["", "-- ", f"{heading} · {word(lang, 'auto')}"]
    logo = "".join(f'<td width="7" height="18" bgcolor="{c}" style="font-size:0;line-height:0">&nbsp;</td>' for c in LOGO)
    result = Text("\n".join(plain).strip() + "\n")
    result.thread = thread
    result.html = (
        f'<!doctype html><html lang="{lang}"><body style="margin:0;padding:16px;background:{PAGE};color:{INK};'
        f'font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.45">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;margin:0 auto">'
        f'<tr><td bgcolor="{BAR}" style="padding:14px 20px;color:#ffffff;border-radius:8px 8px 0 0">'
        f'<table role="presentation" cellpadding="0" cellspacing="0"><tr><td style="padding-right:12px">'
        f'<table role="presentation" cellpadding="0" cellspacing="0"><tr>{logo}</tr></table></td>'
        f'<td style="color:#ffffff"><b style="font-size:16px">{_esc(heading)}</b><br>'
        f'<span style="font-size:12px;color:#c3c9d5">{_esc(subtitle)}</span></td></tr></table></td></tr>'
        f'<tr><td bgcolor="#ffffff" style="padding:20px">{"".join(body)}{button}</td></tr>'
        f'<tr><td bgcolor="#ffffff" style="padding:10px 20px;border-top:1px solid {LINE};color:{MUTED};font-size:12px;'
        f'border-radius:0 0 8px 8px">{_esc(heading)} · {_esc(word(lang, "auto"))}</td></tr></table></body></html>')
    return result
