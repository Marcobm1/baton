package io.github.marcobm1.huo

import android.Manifest
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.net.ConnectivityManager
import android.net.Network
import android.net.Uri
import android.os.Bundle
import android.os.SystemClock
import android.util.Log
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebStorage
import android.widget.FrameLayout
import android.widget.RadioGroup
import android.widget.TextView
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.graphics.Insets
import androidx.core.net.toUri
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.WebViewCompat
import io.github.marcobm1.huo.core.DeepLink
import io.github.marcobm1.huo.core.Links
import io.github.marcobm1.huo.core.Said

/**
 * Huo's window. Other apps only get here through its three doors in the manifest (the icon, "share" and `huo://`);
 * a link in the extra [LINK] is believed only when the app itself sends it.
 */
class MainActivity : ComponentActivity(), Screen {
    private lateinit var store: Store
    private lateinit var root: FrameLayout
    private lateinit var picker: Picker
    var page: Page? = null
        private set
    private var away: View? = null                  // "Huo does not answer"
    private var viewing = ""
    private var front = false
    private var wanted: String? = null              // the page to open when there is somewhere to open it
    private var shared: Shared? = null
    private var asked = false                       // about the notices, once in each start
    private var asking = false                      // about another address
    private var died = 0L
    private var sound: PermissionRequest? = null
    private val told = { page?.tell(); Unit }
    private val back = object : OnBackPressedCallback(false) {
        override fun handleOnBackPressed() { page?.view?.goBack() }
    }

    private val setup = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        if (store.address == null) finish() else begin()
    }
    private val microphone = registerForActivityResult(ActivityResultContracts.RequestPermission()) { given ->
        sound?.let { if (given) it.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)) else it.deny() }
        sound = null
    }
    private val mayTell = registerForActivityResult(ActivityResultContracts.RequestPermission()) { Notices.apply(this) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        window.isNavigationBarContrastEnforced = false
        store = Store(this)
        picker = Picker(this)
        root = FrameLayout(this)
        root.id = R.id.screen
        setContentView(root)
        paint()
        val tells = (WebViewCompat.getCurrentWebViewPackage(this)?.versionName?.substringBefore('.')?.toIntOrNull() ?: 0) >= TELLS_THE_PAGE
        ViewCompat.setOnApplyWindowInsetsListener(root) { view, insets -> clear(view, insets, tells) }
        onBackPressedDispatcher.addCallback(this, back)
        Updater.listen(told)
        wanted = Links.own(savedInstanceState?.getString(LINK))
        if (savedInstanceState == null) take(intent)
        if (page == null && (store.address != null || !asking)) begin()
    }

    /**
     * The page never goes under the bars, the camera's hole or the keyboard: the message box stays above it. But for the
     * line of gestures at the bottom: Huo's pages keep clear of it by themselves (`env(safe-area-inset-bottom)`), so their
     * colour reaches the edge. What is taken here goes on as zero, not as "consumed": WebView would keep the last one.
     */
    private fun clear(view: View, insets: WindowInsetsCompat, tells: Boolean): WindowInsetsCompat {
        val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
        val keys = insets.getInsets(WindowInsetsCompat.Type.ime()).bottom
        val buttons = insets.getInsets(WindowInsetsCompat.Type.tappableElement()).bottom
        val left = if (tells && keys == 0 && buttons == 0) bars.bottom else 0
        view.setPadding(bars.left, bars.top, bars.right, maxOf(bars.bottom, keys) - left)
        return WindowInsetsCompat.Builder(insets)
            .setInsets(WindowInsetsCompat.Type.systemBars(), Insets.of(0, 0, 0, left))
            .setInsets(WindowInsetsCompat.Type.displayCutout(), Insets.NONE)
            .setInsets(WindowInsetsCompat.Type.ime(), Insets.NONE)
            .build()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        take(intent)
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        page?.link?.takeIf { it.isNotEmpty() }?.let { outState.putString(LINK, it) }
    }

    override fun onResume() {
        super.onResume()
        front = true
        look()
        if (page != null && page?.address != store.address) begin()            // changed in the options
        if (away != null) tryAgain.run()
    }

    override fun onPause() {
        front = false
        Notices.viewing = ""
        Work.drop(tryAgain)
        CookieManager.getInstance().flush()
        super.onPause()
    }

    override fun onDestroy() {
        Updater.unlisten(told)
        page?.close()
        page = null
        super.onDestroy()
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        page?.zoom()
        if (away != null) notThere()
        paint()
    }

    // ------------------------------------------------------------------ what opens the app

    private fun take(intent: Intent) {
        when (intent.component?.shortClassName?.substringAfterLast('.')) {
            "DeepDoor" -> intent.dataString?.let(::deep)
            "ShareDoor" -> Shared.from(this, intent)?.let { shared = it; share() } ?: say(R.string.share_nothing)
            "MainActivity" -> Links.own(intent.getStringExtra(LINK))?.let(::go)
        }
    }

    /** The first page, or the question for an address. */
    private fun begin(load: Boolean = true) {
        val address = store.address ?: return setup.launch(Intent(this, SetupActivity::class.java))
        page?.let { shared = shared ?: it.shared; root.removeView(it.view); it.close() }
        back.isEnabled = false
        viewing = ""
        val new = Page(this, address, this)
        page = new
        root.addView(new.view, 0, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        shortcuts(this)
        if (!load) return
        new.open(wanted ?: Links.START)
        wanted = null
    }

    private fun go(link: String) {
        val here = page
        when {
            here == null -> wanted = link
            away != null -> { wanted = link; tryAgain.run() }
            !Links.same(here.link, link) -> here.open(link)
        }
    }

    override fun deep(url: String) {
        val asks = DeepLink.read(url, BuildConfig.DEBUG) ?: return say(R.string.link_not_huo)
        if (asks.address == store.address) return asks.link?.let(::go) ?: Unit
        asking = true
        AlertDialog.Builder(this).setTitle(R.string.other_title)
            .setMessage(getString(if (store.address == null) R.string.other_first else R.string.other_instead, asks.address.origin, store.address?.origin.orEmpty()))
            .setPositiveButton(R.string.other_yes) { _, _ -> move(asks) }
            .setNegativeButton(R.string.other_no) { _, _ -> stay() }
            .setOnCancelListener { stay() }
            .show()
    }

    private fun stay() {
        asking = false
        if (page == null) begin()
    }

    /** He said yes to another address: it is kept only when Huo answers there. */
    private fun move(asks: DeepLink): Unit = Work.aside("asking the new address") {
        val how = Health.check(asks.address)
        Work.screen {
            if (isDestroyed) return@screen
            if (how != Health.GOOD) {
                AlertDialog.Builder(this).setTitle(R.string.away_title).setMessage(how.words)
                    .setPositiveButton(R.string.try_again) { _, _ -> move(asks) }
                    .setNegativeButton(R.string.other_no) { _, _ -> stay() }.setOnCancelListener { stay() }.show()
                return@screen
            }
            asking = false
            change(this, asks.address)
            wanted = asks.link
            begin()
        }
    }

    // ------------------------------------------------------------------ the page

    override fun said(message: Said) {
        when (message) {
            is Said.Look -> { store.bar = message.bar; store.dark = message.dark; paint() }
            is Said.Badge -> store.waiting = message.n          // Android counts the notices on the icon by itself
            is Said.Viewing -> { viewing = message.link; look() }
            Said.Check -> Updater.check(this)
            Said.Download -> Updater.download(this)
            Said.Install -> Updater.install(this)
            Said.Options -> startActivity(Intent(this, OptionsActivity::class.java))
            Said.Hello -> Unit
        }
    }

    /** What he has in front: its notices go, and new ones of it are not shown. */
    private fun look() {
        Notices.viewing = if (front) viewing else ""
        if (front && viewing.isNotEmpty()) Notices.seen(this, viewing)
    }

    override fun loaded(link: String) {
        away?.let(root::removeView)
        away = null
        moved()
        if (Links.door(link)) return                            // nobody is signed in yet
        share()
        Notices.signedIn(this)
        if (!store.picked && !asked) { asked = true; notices() }
    }

    override fun moved() {
        back.isEnabled = page?.view?.canGoBack() == true
    }

    /**
     * Gives the page what another app shares. Huo's chat can change its own address while it opens (to the agent he used
     * last), and what ran in it before that is lost: so it is given to each page that loads until one opens with it.
     */
    private fun share() {
        val here = page ?: return
        shared?.let { here.shared = it }
        shared = null
        val given = here.shared ?: return
        if (here.link.isEmpty() || Links.door(here.link) || here.view.progress < 100 || away != null) return         // the page that loads next takes it
        if (given.again()) here.view.evaluateJavascript(given.script(), null) else { here.shared = null; say(R.string.share_failed) }
    }

    /** The bars have the colour of the page's own; before it says one, the paper of the theme. */
    private fun paint() {
        val night = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES
        val page = store.bar != 0 && away == null
        root.setBackgroundColor(if (page) store.bar else getColor(R.color.ground))
        WindowCompat.getInsetsController(window, root).apply {
            isAppearanceLightStatusBars = if (page) !store.dark else !night
            isAppearanceLightNavigationBars = isAppearanceLightStatusBars
        }
    }

    override fun outside(url: String) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, url.toUri()).addCategory(Intent.CATEGORY_BROWSABLE).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (error: ActivityNotFoundException) {
            Log.w(TAG, "nothing opens it: ${error.javaClass.simpleName}")
            say(R.string.nothing_opens)
        }
    }

    override fun choose(wants: WebChromeClient.FileChooserParams, give: ValueCallback<Array<Uri>>) = picker.ask(wants, give)

    override fun microphone(request: PermissionRequest) {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            request.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE))
        } else {
            sound?.deny()
            sound = request
            microphone.launch(Manifest.permission.RECORD_AUDIO)
        }
    }

    /** Its process ended: a WebView in that state cannot be used again. Twice in a row, it is the page itself: he is told. */
    override fun died() {
        val old = page ?: return
        val now = SystemClock.elapsedRealtime()
        val twice = died != 0L && now - died < 30_000
        died = now
        wanted = if (twice) Links.START else old.last.ifEmpty { Links.START }
        begin(load = !twice)
        if (twice) silent(Health.DIED)
    }

    // ------------------------------------------------------------------ when Huo does not answer

    private val tryAgain = object : Runnable {
        override fun run() {
            Work.drop(this)
            val address = store.address ?: return
            Work.aside("asking Huo whether it is there") {
                val how = Health.check(address)
                Work.screen {
                    if (away == null || isDestroyed) return@screen
                    if (how == Health.GOOD) {
                        val link = wanted ?: page?.link?.ifEmpty { null } ?: Links.START
                        wanted = null
                        page?.open(link)                // the notice stays until the page has loaded
                    } else {
                        silent(how)
                    }
                }
            }
        }
    }

    private val network = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) = Work.screen { if (away != null && front) tryAgain.run() }
    }

    override fun onStart() {
        super.onStart()
        page?.view?.onResume()
        getSystemService(ConnectivityManager::class.java).registerDefaultNetworkCallback(network)
    }

    override fun onStop() {
        page?.view?.onPause()
        getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(network)
        super.onStop()
    }

    private var why = Health.SILENT

    override fun silent(why: Health) {
        this.why = why
        if (!isDestroyed) notThere()
    }

    /** Covers the page. Again, when the phone turns to night: this is not a page that changes its colours by itself. */
    private fun notThere() {
        away?.let(root::removeView)
        val shown = LayoutInflater.from(this).inflate(R.layout.away, root, false)
        shown.findViewById<TextView>(R.id.why).setText(why.words)
        shown.findViewById<TextView>(R.id.where).text = store.address?.origin
        shown.findViewById<View>(R.id.again).setOnClickListener { tryAgain.run() }
        shown.findViewById<View>(R.id.options).setOnClickListener { startActivity(Intent(this, OptionsActivity::class.java)) }
        root.addView(shown)
        away = shown
        paint()
        Work.drop(tryAgain)
        if (front) Work.later(5000, tryAgain)
    }

    // ------------------------------------------------------------------ the notices, once

    private fun notices() {
        val view = layoutInflater.inflate(R.layout.notices, root, false)
        val choice = view.findViewById<RadioGroup>(R.id.notices)
        choice.check(choice(store.notices))
        AlertDialog.Builder(this).setTitle(R.string.notices_title).setView(view)
            .setPositiveButton(R.string.notices_do) { _, _ ->
                store.notices = choice(choice.checkedRadioButtonId)
                askToTell(this, store.notices, mayTell::launch)
            }.show()
    }

    private fun say(words: Int) = Toast.makeText(this, words, Toast.LENGTH_LONG).show()

    companion object {
        const val LINK = "link"
        private const val TELLS_THE_PAGE = 136          // the first WebView that tells a page of the phone's edges

        /** Another Huo: nothing of the one before stays, neither its session nor its notices. */
        fun change(activity: ComponentActivity, address: io.github.marcobm1.huo.core.Address) {
            val store = Store(activity)
            if (store.address == address) return
            val first = store.address == null
            FeedService.stop(activity)
            store.address = address
            if (first) return
            Notices.forget(activity)
            CookieManager.getInstance().removeAllCookies(null)
            WebStorage.getInstance().deleteAllData()
        }

        fun choice(notices: Store.Notices) = when (notices) {
            Store.Notices.NOW -> R.id.notices_now
            Store.Notices.QUARTER -> R.id.notices_quarter
            Store.Notices.OFF -> R.id.notices_off
        }

        fun choice(id: Int) = when (id) {
            R.id.notices_now -> Store.Notices.NOW
            R.id.notices_off -> Store.Notices.OFF
            else -> Store.Notices.QUARTER
        }

        /** Android asks him by itself after this; the reason is in what he has just read. */
        fun askToTell(activity: ComponentActivity, chosen: Store.Notices, ask: (String) -> Unit) {
            val missing = android.os.Build.VERSION.SDK_INT >= 33 &&
                activity.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
            if (chosen != Store.Notices.OFF && missing) ask(Manifest.permission.POST_NOTIFICATIONS) else Notices.apply(activity)
        }
    }
}
