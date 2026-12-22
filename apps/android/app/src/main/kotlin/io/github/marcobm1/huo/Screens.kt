package io.github.marcobm1.huo

import android.annotation.SuppressLint
import android.content.Intent
import android.content.res.Configuration
import android.net.Uri
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.text.format.DateUtils
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.RadioGroup
import android.widget.Switch
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.net.toUri
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import io.github.marcobm1.huo.core.Address
import io.github.marcobm1.huo.core.UpdateState.State

/** The app's own screens share the paper of the pages and keep clear of the bars and the keyboard. */
private fun ComponentActivity.paper(layout: Int) {
    enableEdgeToEdge()
    window.isNavigationBarContrastEnforced = false
    setContentView(layout)
    val night = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES
    val root = findViewById<View>(R.id.screen)
    WindowCompat.getInsetsController(window, root).apply { isAppearanceLightStatusBars = !night; isAppearanceLightNavigationBars = !night }
    ViewCompat.setOnApplyWindowInsetsListener(root) { view, insets ->
        val taken = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
        view.setPadding(taken.left, taken.top, taken.right, taken.bottom)
        WindowInsetsCompat.CONSUMED
    }
}

/** Where his Huo is. */
class SetupActivity : ComponentActivity() {
    private lateinit var box: EditText
    private lateinit var go: Button
    private lateinit var says: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        paper(R.layout.setup)
        box = findViewById(R.id.address)
        go = findViewById(R.id.connect)
        says = findViewById(R.id.says)
        if (savedInstanceState == null) box.setText(Store(this).address?.origin.orEmpty())
        go.setOnClickListener { connect() }
        box.setOnEditorActionListener { _, action, _ -> (action == EditorInfo.IME_ACTION_GO).also { if (it) connect() } }
    }

    private fun say(words: Int) {
        says.visibility = View.VISIBLE
        says.setText(words)
    }

    private fun connect() {
        val address = when (val typed = Address.typed(box.text.toString(), BuildConfig.DEBUG)) {
            is Address.Typed.Good -> typed.address
            Address.Typed.NotOne -> return say(R.string.address_not_one)
            Address.Typed.NotSafe -> return say(R.string.address_not_safe)
        }
        go.isEnabled = false
        say(R.string.address_asking)
        Work.aside("asking the address") {
            val how = Health.check(address)
            Work.screen {
                go.isEnabled = true
                if (how != Health.GOOD) return@screen say(how.words)
                MainActivity.change(this, address)
                setResult(RESULT_OK)
                finish()
            }
        }
    }
}

class OptionsActivity : ComponentActivity() {
    private lateinit var store: Store
    private val told = { update() }
    private val mayTell = registerForActivityResult(ActivityResultContracts.RequestPermission()) { Notices.apply(this); show() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        paper(R.layout.options)
        store = Store(this)
        findViewById<View>(R.id.change).setOnClickListener { startActivity(Intent(this, SetupActivity::class.java)) }
        findViewById<RadioGroup>(R.id.notices).apply {
            check(MainActivity.choice(store.notices))
            setOnCheckedChangeListener { _, id ->
                store.notices = MainActivity.choice(id)
                MainActivity.askToTell(this@OptionsActivity, store.notices, mayTell::launch)
                show()
            }
        }
        findViewById<Switch>(R.id.every).apply {
            isChecked = store.everyAnswer
            setOnCheckedChangeListener { _, on -> store.everyAnswer = on }
        }
        findViewById<View>(R.id.blocked).setOnClickListener {
            startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName))
        }
        findViewById<View>(R.id.awake).setOnClickListener { awake() }
        findViewById<View>(R.id.update).setOnClickListener {
            when (Updater.state.state) {
                State.AVAILABLE -> Updater.download(this)
                State.READY -> Updater.install(this)
                else -> Updater.check(this)
            }
        }
        findViewById<View>(R.id.close).setOnClickListener { finish() }
        Updater.listen(told)
    }

    override fun onResume() {
        super.onResume()
        show()
    }

    override fun onDestroy() {
        Updater.unlisten(told)
        super.onDestroy()
    }

    /** Android asks him; without it, a phone that sleeps for hours may put the open question to sleep too. */
    @SuppressLint("BatteryLife")            // the rule is of Google's shop, where this app is not
    private fun awake() = startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, "package:$packageName".toUri()))

    private fun show() {
        findViewById<TextView>(R.id.where).text = store.address?.origin ?: getString(R.string.address_none)
        val on = store.notices != Store.Notices.OFF
        visible(R.id.blocked, on && !Notices.allowed(this))
        visible(R.id.awake, store.notices == Store.Notices.NOW && !getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName))
        findViewById<View>(R.id.every).isEnabled = on
        val last = store.answered
        findViewById<TextView>(R.id.heard).text = when {
            store.stopped == "out" -> getString(R.string.heard_out)
            store.stopped == "looks" -> getString(R.string.heard_looks)
            last == 0L -> getString(R.string.heard_never)
            else -> getString(R.string.heard_last, DateUtils.getRelativeTimeSpanString(last, System.currentTimeMillis(), DateUtils.MINUTE_IN_MILLIS))
        }
        visible(R.id.heard, on)
        update()
    }

    private fun update() {
        val state = Updater.state
        findViewById<TextView>(R.id.version).text = getString(R.string.version, BuildConfig.VERSION_NAME)
        findViewById<TextView>(R.id.news).text = when (state.state) {
            State.CURRENT -> getString(R.string.update_current)
            State.CHECKING -> getString(R.string.update_checking)
            State.AVAILABLE -> getString(R.string.update_available, state.version)
            State.DOWNLOADING -> getString(R.string.update_downloading, state.version, state.percent)
            State.READY -> getString(R.string.update_ready, state.version)
            State.INSTALLING -> getString(R.string.update_installing)
            State.FAILED -> state.error
            State.OFF -> getString(R.string.update_off)
        }
        findViewById<Button>(R.id.update).apply {
            visibility = if (state.state == State.OFF) View.GONE else View.VISIBLE
            isEnabled = state.state !in setOf(State.CHECKING, State.DOWNLOADING, State.INSTALLING)
            setText(when (state.state) {
                State.AVAILABLE, State.DOWNLOADING -> R.string.update_get
                State.READY, State.INSTALLING -> R.string.update_put
                else -> R.string.update_look
            })
        }
    }

    private fun visible(id: Int, yes: Boolean) { findViewById<View>(id).visibility = if (yes) View.VISIBLE else View.GONE }
}

/** What a long press on the icon offers: the same pages as the web app's (baton/routes/api.py). */
fun shortcuts(activity: ComponentActivity) {
    fun one(id: String, name: Int, icon: Int, link: String) = ShortcutInfoCompat.Builder(activity, id)
        .setShortLabel(activity.getString(name)).setIcon(IconCompat.createWithResource(activity, icon))
        .setIntent(Intent(activity, MainActivity::class.java).setAction(Intent.ACTION_VIEW).setData(Uri.fromParts("huo-shortcut", id, null)).putExtra(MainActivity.LINK, link))
        .build()
    ShortcutManagerCompat.setDynamicShortcuts(activity, listOf(
        one("chat", R.string.shortcut_chat, R.drawable.shortcut_chat, "/chat"),
        one("tasks", R.string.shortcut_tasks, R.drawable.shortcut_tasks, "/tasks"),
        one("quotas", R.string.shortcut_quotas, R.drawable.shortcut_quotas, "/quotas"),
    ))
}
