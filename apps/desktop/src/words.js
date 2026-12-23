// Everything the shell says by itself, in his language. The pages of Huo have their own.

const EN = {
  menu_cut: "Cut", menu_copy: "Copy", menu_paste: "Paste", menu_all: "Select all",
  menu_link: "Copy link", menu_mail: "Copy address", menu_learn: "Add to dictionary", menu_none: "No suggestions",
  menu_picture: "Copy image", menu_picture_save: "Save image as…",

  tray_open: "Open Huo", tray_options: "Options…", tray_quit: "Quit",
  tray_waiting: "%s waiting for you",
  tray_kept: "Huo stays here", tray_kept_body: "It keeps telling you what is new. Quit it, or change this, from its icon next to the clock.",

  up_check: "Look for a new version", up_checking: "Looking for a new version…", up_current: "The app is up to date",
  up_available: "Download version %s", up_downloading: "Downloading %s: %p%", up_ready: "Install version %s and open again",
  up_installing: "Installing…", up_failed: "Try the update again", up_off: "This copy does not update by itself",
  up_found_title: "New version of the Huo app", up_found_body: "Version %s is out. Press to download it.",
  up_ready_title: "Version %s is ready", up_ready_body: "Press to install it: the app closes and opens again.",
  why_none: "There is no published version yet.", why_offline: "The downloads page does not answer.", why_damaged: "What arrived is not what was published. Nothing was installed.",

  away_title: "Huo does not answer", away_here: "Nothing answers at %s. Huo is probably not running.",
  away_there: "Nothing answers at %s. Check that this computer is online and that Tailscale or your VPN is connected.",
  away_start: "Start Huo", away_starting: "Starting Huo…", away_again: "Try again", away_other: "Another address…",
  away_auto: "Checking again by itself every few seconds.",
  away_no_task: "Windows has no scheduled task called Baton, or could not run it.",

  op_title: "Options", op_address: "Address of Huo", op_address_hint: "https, or http on this computer.", op_save: "Save", op_looking: "Looking…", op_saved: "Saved.",
  op_notices: "Notices", op_notices_on: "Tell me what is new", op_short: "Also every ordinary answer",
  op_app: "App", op_tray: "Keep it next to the clock when I close the window", op_login: "Start with Windows",
  op_version: "Version %s",
  bad_empty: "Write an address.", bad_bad: "That is not an address.", bad_http: "Only this computer can use http. For any other, https.",
  bad_down: "Nothing answers there.", bad_other: "Something answers there, but it is not Huo.",

  ask_title: "Another Huo", ask_text: "Open the Huo at %s from now on?", ask_more: "A link asked for it. Now this app opens %s. Say yes only if you were expecting this.",
  ask_yes: "Open it", ask_no: "No",

  file_failed: "The download did not finish",
};

const ES = {
  menu_cut: "Cortar", menu_copy: "Copiar", menu_paste: "Pegar", menu_all: "Seleccionar todo",
  menu_link: "Copiar enlace", menu_mail: "Copiar dirección", menu_learn: "Añadir al diccionario", menu_none: "Sin sugerencias",
  menu_picture: "Copiar imagen", menu_picture_save: "Guardar imagen como…",

  tray_open: "Abrir Huo", tray_options: "Opciones…", tray_quit: "Salir",
  tray_waiting: "%s te esperan",
  tray_kept: "Huo sigue aquí", tray_kept_body: "Te sigue avisando de lo nuevo. Ciérralo del todo, o cambia esto, desde su icono junto al reloj.",

  up_check: "Buscar una versión nueva", up_checking: "Buscando una versión nueva…", up_current: "La aplicación está al día",
  up_available: "Descargar la versión %s", up_downloading: "Descargando la %s: %p %", up_ready: "Instalar la versión %s y volver a abrir",
  up_installing: "Instalando…", up_failed: "Reintentar la actualización", up_off: "Esta copia no se actualiza sola",
  up_found_title: "Versión nueva de la aplicación de Huo", up_found_body: "Ha salido la versión %s. Pulsa para descargarla.",
  up_ready_title: "La versión %s está lista", up_ready_body: "Pulsa para instalarla: la aplicación se cierra y se vuelve a abrir.",
  why_none: "Todavía no hay ninguna versión publicada.", why_offline: "La página de descargas no responde.", why_damaged: "Lo que llegó no es lo que se publicó. No se ha instalado nada.",

  away_title: "Huo no responde", away_here: "Nadie responde en %s. Lo más probable es que Huo no esté en marcha.",
  away_there: "Nadie responde en %s. Comprueba que este ordenador tiene conexión y que Tailscale o tu VPN está conectada.",
  away_start: "Arrancar Huo", away_starting: "Arrancando Huo…", away_again: "Reintentar", away_other: "Otra dirección…",
  away_auto: "Vuelvo a comprobarlo solo cada pocos segundos.",
  away_no_task: "Windows no tiene una tarea programada llamada Baton, o no ha podido iniciarla.",

  op_title: "Opciones", op_address: "Dirección de Huo", op_address_hint: "https, o http en este ordenador.", op_save: "Guardar", op_looking: "Mirando…", op_saved: "Guardada.",
  op_notices: "Avisos", op_notices_on: "Avisarme de lo nuevo", op_short: "También de cada respuesta normal",
  op_app: "Aplicación", op_tray: "Dejarla junto al reloj al cerrar la ventana", op_login: "Abrirla al iniciar Windows",
  op_version: "Versión %s",
  bad_empty: "Escribe una dirección.", bad_bad: "Eso no es una dirección.", bad_http: "Solo este ordenador puede usar http. Para cualquier otro, https.",
  bad_down: "Ahí no responde nadie.", bad_other: "Ahí responde algo, pero no es Huo.",

  ask_title: "Otro Huo", ask_text: "¿Abrir desde ahora el Huo de %s?", ask_more: "Lo ha pedido un enlace. Ahora esta aplicación abre %s. Di que sí solo si lo esperabas.",
  ask_yes: "Abrirlo", ask_no: "No",

  file_failed: "La descarga no ha terminado",
};

export const WORDS = { en: EN, es: ES };

/** `words(key, value, percent)`, in Spanish when his system is and in English in any other case. */
export function speak(language) {
  const lang = /^es\b/i.test(language ?? "") ? "es" : "en";
  const words = (key, value = "", percent = "") => WORDS[lang][key].replace("%s", () => String(value)).replace("%p", () => String(percent));
  words.lang = lang;
  words.all = WORDS[lang];
  return words;
}
