// 桌面分身 (child session) viewer for bd2-auto.
//
// Opens this Windows user's child session: a second, independent desktop with
// its own mouse and keyboard, shown here in a window (1920x1080, scaled to
// fit). The game and the tool run inside it, so they never touch the real
// cursor. Minimising keeps it on the taskbar like any window (Leo, 2026-10-03),
// or, with the tool's 设置「最小化到托盘」 on (tray-minimize.txt, player
// 2026-12-04), only in the icon at the bottom right: one click opens it. The
// window stays minimised either way, so the session and its display keep
// running (setup.ps1 sets RemoteDesktop_SuppressWhenMinimized). Closing
// the window ends the clone: it signs out, which closes the game and the tool
// inside (Leo, 2026-10-03; BetterGI does the same). It asks 直接關掉 or
// 搬回桌面, which then opens the game on the user's own desktop.
//
// Sign-in: Windows' own sign-in box asks for the account password (a PIN
// cannot sign in to the clone). Ticking its 「記住」 box keeps the password in
// Windows Credential Manager (encrypted for this Windows user, target
// bd2-auto/clone-desktop), and later opens sign in with it (Leo chose this,
// 2026-10-03). A saved password that stops working is deleted. Nothing is
// written anywhere else.
//
// Adapted from ChildStream (https://github.com/mattxslv/childstream,
// src/ChildStream.cs, commit d41693e), MIT License, Copyright (c) 2026
// mattxslv. See LICENSE-childstream.txt in this folder.
//
// Build and one-time setup: tools/clone_desktop/setup.ps1.
//   CloneDesktop.exe              open the clone desktop
//   CloneDesktop.exe -user NAME   pre-fill NAME in Windows' sign-in box
//   CloneDesktop.exe -move URI    on close, offer 搬回桌面: end the clone, then
//                                 open URI (the game) on the user's desktop
//   CloneDesktop.exe -launch EXE -args ARGS -cwd DIR
//                                 after sign-in, start EXE inside the clone
//                                 once (skipped when it already runs there);
//                                 the result goes to launch-result.txt
//   CloneDesktop.exe -check       exit code 0 when child sessions are enabled
//   CloneDesktop.exe -enable      enable child sessions (needs Administrator)
//   CloneDesktop.exe -disable     disable child sessions (needs Administrator)
// Everything is logged to %LOCALAPPDATA%\bd2-auto\clone-desktop\viewer.log.
//
// C# 5 only: it is compiled by the csc.exe that ships with .NET Framework 4.

using System;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

// Windows' taskbar buttons (shobjidl.h): 最小化到托盘 takes the window's
// button off while it is minimised, without hiding the window.
[ComImport, Guid("56FDF342-FD6D-11d0-958A-006097C9A090"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ITaskbarList
{
    void HrInit();
    void AddTab(IntPtr hwnd);
    void DeleteTab(IntPtr hwnd);
    void ActivateTab(IntPtr hwnd);
    void SetActiveAlt(IntPtr hwnd);
}

[ComImport, Guid("56FDF344-FD6D-11d0-958A-006097C9A090")]
class TaskbarListClass { }

[ComImport, Guid("302D8188-0052-4807-806A-362B628F9AC5"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMsRdpExtendedSettings
{
    void put_Property([MarshalAs(UnmanagedType.BStr)] string name, ref object value);
    void get_Property([MarshalAs(UnmanagedType.BStr)] string name, out object value);
}

// Events of the RDP control (DIID_IMsTscAxEvents), only the ones logged here.
[ComImport, Guid("336D5562-EFA8-482E-8CB3-C5C0FC7A7DB6"), InterfaceType(ComInterfaceType.InterfaceIsIDispatch)]
public interface IMsTscAxEvents
{
    [DispId(1)] void OnConnecting();
    [DispId(2)] void OnConnected();
    [DispId(3)] void OnLoginComplete();
    [DispId(4)] void OnDisconnected(int discReason);
    [DispId(10)] void OnFatalError(int errorCode);
    [DispId(11)] void OnWarning(int warningCode);
    [DispId(22)] void OnLogonError(int lError);
}

[ClassInterface(ClassInterfaceType.None)]
public class RdpEvents : IMsTscAxEvents
{
    public int DisconnectReason = -1;
    public DateTime LoginTime = DateTime.MinValue;
    public void OnConnecting() { Program.Log("event: connecting"); }
    public void OnConnected() { Program.Log("event: connected"); }
    public void OnLoginComplete() { LoginTime = DateTime.Now; Program.Log("event: login complete"); }
    public void OnDisconnected(int discReason) { DisconnectReason = discReason; Program.Log("event: disconnected, reason " + discReason); }
    public void OnFatalError(int errorCode) { Program.Log("event: fatal error " + errorCode); }
    public void OnWarning(int warningCode) { Program.Log("event: warning " + warningCode); }
    public void OnLogonError(int lError) { Program.Log("event: logon error " + lError); }
}

// Microsoft RDP Client Control (MsTscAx).
public class RdpBox : AxHost
{
    public readonly RdpEvents Sink = new RdpEvents();
    ConnectionPointCookie cookie;

    public RdpBox() : base("8B918B82-7985-4C24-89DF-C33AD2BBFBCD") { }
    public object Ocx { get { return GetOcx(); } }

    protected override void CreateSink()
    {
        try { cookie = new ConnectionPointCookie(GetOcx(), Sink, typeof(IMsTscAxEvents)); }
        catch (Exception ex) { Program.Log("event sink failed: " + ex.Message); }
    }

    protected override void DetachSink()
    {
        try { if (cookie != null) cookie.Disconnect(); }
        catch { }
        cookie = null;
    }
}

// The user's own mouse and keyboard while the viewer is open (YES-BD2 #173,
// 2026-12-23: clicks on title bars and other programs did nothing until
// Ctrl+Alt+Del, and viewer.log could not say who held the mouse; Alt+F4 went
// into the clone, where the game closed).
// - The mouse still captured by the viewer with another window in front and
//   no button pressed is let go.
// - A mouse button that reads as held for long is logged, with the program in
//   front and who has the mouse (program and window class only, no titles).
// - Alt+F4 on the viewer closes the viewer (it asks first), not the game.
static class InputWatch
{
    [StructLayout(LayoutKind.Sequential)]
    struct Rect { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    struct GuiThreadInfo
    {
        public int Size;
        public int Flags;
        public IntPtr Active, Focus, Capture, MenuOwner, MoveSize, Caret;
        public Rect CaretRect;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct KeyInfo { public int Key, Scan, Flags, Time; public IntPtr Extra; }

    delegate IntPtr HookProc(int code, IntPtr message, IntPtr data);
    delegate bool EnumProc(IntPtr window, IntPtr data);

    [DllImport("user32.dll")] static extern bool GetGUIThreadInfo(uint thread, ref GuiThreadInfo info);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] static extern bool ReleaseCapture();
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window, uint message, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent, EnumProc callback, IntPtr data);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr window, StringBuilder name, int size);
    [DllImport("user32.dll", SetLastError = true)] static extern IntPtr SetWindowsHookEx(int id, HookProc proc, IntPtr module, uint thread);
    [DllImport("user32.dll")] static extern bool UnhookWindowsHookEx(IntPtr hook);
    [DllImport("user32.dll")] static extern IntPtr CallNextHookEx(IntPtr hook, int code, IntPtr message, IntPtr data);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr GetModuleHandle(string name);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();

    const int KeyboardHook = 13, KeyF4 = 0x73, AltDown = 0x20, KeyReleased = 0x80;
    const uint CancelMode = 0x001F;
    // Two polls (2 s each) in a row: never in the middle of a click.
    const int CaptureLooks = 2;
    const double HeldSeconds = 10;

    static readonly int[] Buttons = { 0x01, 0x02, 0x04, 0x05, 0x06 };
    static readonly string[] ButtonNames = { "left", "right", "middle", "X1", "X2" };
    static readonly DateTime[] heldSince = new DateTime[5];
    static readonly bool[] heldLogged = new bool[5];
    static int captureLooks;
    // The RDP control puts its own keyboard hook on when its picture gets the
    // focus, and the newest hook is asked first.  2K 2026-12-23: with ours put
    // on again only every 2 s, Alt+F4 0.05-1.6 s after a click into the
    // picture still went into the clone.  So: again at every fast look for a
    // while after the focus moved, then now and then.
    public const int FastLookMs = 50;
    const double RehookSeconds = 3, RehookEverySeconds = 2;
    // Alt+F4 held down repeats: one question until F4 is up (2K: 8 in 1.5 s).
    // An up that never came is given up after this long without a repeat.
    const double KeyGoneSeconds = 1.5;
    static IntPtr lastFocus = IntPtr.Zero;
    static DateTime focusMoved = DateTime.MinValue, hookedAt = DateTime.MinValue, keySeen = DateTime.MinValue;
    static IntPtr hook = IntPtr.Zero;
    static HookProc hookProc;  // kept: Windows calls it as long as the hook is on
    static Form viewer;

    static GuiThreadInfo InfoOf(uint thread)
    {
        var info = new GuiThreadInfo();
        info.Size = Marshal.SizeOf(typeof(GuiThreadInfo));
        return GetGUIThreadInfo(thread, ref info) ? info : new GuiThreadInfo();
    }

    static IntPtr CaptureOf(uint thread) { return InfoOf(thread).Capture; }

    static string Describe(IntPtr window)
    {
        if (window == IntPtr.Zero) return "none";
        var name = new StringBuilder(128);
        GetClassName(window, name, name.Capacity);
        uint process;
        GetWindowThreadProcessId(window, out process);
        string program = "pid " + process;
        try
        {
            using (var running = System.Diagnostics.Process.GetProcessById((int)process)) program = running.ProcessName;
        }
        catch { }
        return program + "/" + name;
    }

    // The window of the viewer (the RDP control may use its own thread) that
    // has the mouse captured.
    static IntPtr ViewerCapture(Form form, out uint owner)
    {
        uint process;
        uint own = GetWindowThreadProcessId(form.Handle, out process);
        var threads = new System.Collections.Generic.List<uint>();
        threads.Add(own);
        EnumChildWindows(form.Handle, delegate(IntPtr window, IntPtr data)
        {
            uint child;
            uint thread = GetWindowThreadProcessId(window, out child);
            if (thread != 0 && !threads.Contains(thread)) threads.Add(thread);
            return true;
        }, IntPtr.Zero);
        foreach (uint thread in threads)
        {
            IntPtr window = CaptureOf(thread);
            if (window != IntPtr.Zero) { owner = thread; return window; }
        }
        owner = 0;
        return IntPtr.Zero;
    }

    static bool Pressed()
    {
        foreach (DateTime since in heldSince) if (since != DateTime.MinValue) return true;
        return false;
    }

    // Each fast look: a button that stays down.
    static void LookAtButtons(IntPtr front)
    {
        for (int i = 0; i < Buttons.Length; i++)
        {
            int state = GetAsyncKeyState(Buttons[i]);
            // The low bit: pressed again since the last look, so a new press.
            bool again = (state & 1) != 0 && heldSince[i] != DateTime.MinValue;
            if ((state & 0x8000) == 0 || again)
            {
                if (heldLogged[i])
                    Program.Log("mouse: " + ButtonNames[i] + " button up after " +
                                (int)(DateTime.Now - heldSince[i]).TotalSeconds + " s");
                heldLogged[i] = false;
                heldSince[i] = (state & 0x8000) == 0 ? DateTime.MinValue : DateTime.Now;
                continue;
            }
            if (heldSince[i] == DateTime.MinValue) heldSince[i] = DateTime.Now;
            else if (!heldLogged[i] && (DateTime.Now - heldSince[i]).TotalSeconds >= HeldSeconds)
            {
                heldLogged[i] = true;
                uint process;
                uint thread = GetWindowThreadProcessId(front, out process);
                Program.Log("mouse: " + ButtonNames[i] + " button reads as held for " + (int)HeldSeconds + " s, front " +
                            Describe(front) + ", mouse captured there by " + Describe(CaptureOf(thread)));
            }
        }
    }

    // Each poll of the viewer's timer.
    public static void LookAtCapture(Form form)
    {
        IntPtr front = GetForegroundWindow();
        LookAtButtons(front);
        uint frontProcess;
        GetWindowThreadProcessId(front, out frontProcess);
        bool ours;
        using (var self = System.Diagnostics.Process.GetCurrentProcess()) ours = frontProcess == (uint)self.Id;
        uint owner = 0;
        IntPtr captured = ours || Pressed() ? IntPtr.Zero : ViewerCapture(form, out owner);
        if (captured == IntPtr.Zero) { captureLooks = 0; return; }
        if (++captureLooks < CaptureLooks) return;
        captureLooks = 0;
        Program.Log("mouse: still captured by the viewer (" + Describe(captured) + ") with " + Describe(front) +
                    " in front and no button pressed, letting go");
        PostMessage(captured, CancelMode, IntPtr.Zero, IntPtr.Zero);
        if (owner == GetCurrentThreadId()) ReleaseCapture();
    }

    // Any key of the keyboard; below 8 are the mouse buttons.
    public static bool KeyDown()
    {
        for (int key = 8; key < 255; key++) if ((GetAsyncKeyState(key) & 0x8000) != 0) return true;
        return false;
    }

    static bool KeyHeld() { return (DateTime.Now - keySeen).TotalSeconds < KeyGoneSeconds; }

    // Every FastLookMs, and as soon as the viewer comes to the front.
    public static void Look(Form form)
    {
        IntPtr front = GetForegroundWindow();
        LookAtButtons(front);
        viewer = form;
        // Only while the viewer is in front: the RDP control sends every key
        // into the clone then.
        if (front != form.Handle)
        {
            lastFocus = IntPtr.Zero;
            // Its question is up and F4 still down: the repeats must not answer it.
            if (!KeyHeld()) StopKeys();
            return;
        }
        uint process;
        IntPtr focus = InfoOf(GetWindowThreadProcessId(front, out process)).Focus;
        DateTime now = DateTime.Now;
        if (focus != lastFocus || hook == IntPtr.Zero) { lastFocus = focus; focusMoved = now; }
        if (hook != IntPtr.Zero && (now - focusMoved).TotalSeconds > RehookSeconds
            && (now - hookedAt).TotalSeconds < RehookEverySeconds) return;
        if (hookProc == null) hookProc = OnKey;
        IntPtr old = hook;
        hook = SetWindowsHookEx(KeyboardHook, hookProc, GetModuleHandle(null), 0);
        hookedAt = now;
        if (hook == IntPtr.Zero)
        {
            int error = Marshal.GetLastWin32Error();
            if (!hookFailed) Program.Log("Alt+F4 watch not started: error " + error);
            hookFailed = true;
            hook = old;  // the one before still works
            return;
        }
        hookFailed = false;
        if (old != IntPtr.Zero) UnhookWindowsHookEx(old);
    }

    static bool hookFailed;

    public static void StopKeys()
    {
        if (hook == IntPtr.Zero) return;
        UnhookWindowsHookEx(hook);
        hook = IntPtr.Zero;
    }

    static IntPtr OnKey(int code, IntPtr message, IntPtr data)
    {
        try
        {
            if (code == 0 && viewer != null)
            {
                var key = (KeyInfo)Marshal.PtrToStructure(data, typeof(KeyInfo));
                if (key.Key == KeyF4)
                {
                    bool held = KeyHeld();
                    if ((key.Flags & KeyReleased) != 0)
                    {
                        keySeen = DateTime.MinValue;
                        if (held) return (IntPtr)1;  // its down was kept too
                    }
                    else if (held)
                    {
                        keySeen = DateTime.Now;
                        return (IntPtr)1;
                    }
                    else if ((key.Flags & AltDown) != 0 && GetForegroundWindow() == viewer.Handle)
                    {
                        keySeen = DateTime.Now;
                        viewer.BeginInvoke((MethodInvoker)delegate
                        {
                            Program.Log("Alt+F4 on the viewer: asking to close it, not sent into the clone");
                            viewer.Close();
                        });
                        return (IntPtr)1;
                    }
                }
            }
        }
        catch (Exception ex) { Program.Log("Alt+F4 watch: " + ex.Message); }
        return CallNextHookEx(IntPtr.Zero, code, message, data);
    }
}

static class Program
{
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct CredUiInfo
    {
        public int cbSize;
        public IntPtr hwndParent;
        public string pszMessageText;
        public string pszCaptionText;
        public IntPtr hbmBanner;
    }

    [DllImport("credui.dll", CharSet = CharSet.Unicode)]
    static extern int CredUIPromptForWindowsCredentials(ref CredUiInfo info, int authError, ref uint authPackage,
        IntPtr inBuffer, uint inBufferSize, out IntPtr outBuffer, out uint outBufferSize, ref bool save, int flags);
    [DllImport("credui.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CredPackAuthenticationBuffer(int flags, string userName, string password, IntPtr packed, ref int packedSize);
    [DllImport("credui.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CredUnPackAuthenticationBuffer(int flags, IntPtr buffer, uint bufferSize, StringBuilder userName,
        ref int userNameSize, StringBuilder domain, ref int domainSize, StringBuilder password, ref int passwordSize);

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct Credential
    {
        public int Flags;
        public int Type;
        public string TargetName;
        public string Comment;
        public long LastWritten;
        public int CredentialBlobSize;
        public IntPtr CredentialBlob;
        public int Persist;
        public int AttributeCount;
        public IntPtr Attributes;
        public string TargetAlias;
        public string UserName;
    }

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CredWrite(ref Credential credential, int flags);
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CredRead(string target, int type, int flags, out IntPtr credential);
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CredDelete(string target, int type, int flags);
    [DllImport("advapi32.dll")]
    static extern void CredFree(IntPtr buffer);

    const int CreduiwinGeneric = 0x1, CreduiwinCheckbox = 0x2, CredPackGenericCredentials = 0x4;
    const int CredTypeGeneric = 1, CredPersistLocalMachine = 2;
    const string SavedTarget = "bd2-auto/clone-desktop";

    [DllImport("wtsapi32.dll", SetLastError = true)]
    static extern bool WTSEnableChildSessions(bool enable);
    [DllImport("wtsapi32.dll")]
    static extern bool WTSIsChildSessionsEnabled(out bool enabled);
    [DllImport("wtsapi32.dll")]
    static extern bool WTSGetChildSessionId(out uint sessionId);
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct SessionInfo { public int Id; public IntPtr Name; public int State; }
    [DllImport("wtsapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool WTSEnumerateSessionsW(IntPtr server, int reserved, int version, out IntPtr list, out int count);
    [DllImport("wtsapi32.dll")]
    static extern void WTSFreeMemory(IntPtr memory);

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool LogonUser(string user, string domain, string password, int logonType, int provider, out IntPtr token);
    [DllImport("kernel32.dll")]
    static extern bool CloseHandle(IntPtr handle);
    delegate bool EnumWindowsProc(IntPtr window, IntPtr data);
    [DllImport("user32.dll")]
    static extern bool EnumWindows(EnumWindowsProc callback, IntPtr data);
    [DllImport("user32.dll")]
    static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
    [DllImport("user32.dll")]
    static extern bool EnumChildWindows(IntPtr parent, EnumWindowsProc callback, IntPtr data);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetClassName(IntPtr window, StringBuilder name, int size);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetWindowText(IntPtr window, StringBuilder text, int size);
    [DllImport("user32.dll")]
    static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll")]
    static extern bool PostMessage(IntPtr window, uint message, IntPtr wParam, IntPtr lParam);

    const string Title = "桌面分身";
    // The tool's 1080p reference size; the window scales it to fit.  The tool
    // in the clone puts the game in fullscreen, which fills exactly this (a
    // window with its title bar did not fit and the taskbar covered it).
    const int DesktopWidth = 1920, DesktopHeight = 1080;
    // A wrong password must not lock the account: a logon that has never
    // worked is not retried, and reconnects stop after a few failures.
    const int MaxReconnects = 3;
    // Wrong passwords typed in the sign-in box before giving up (Windows 11
    // locks an account after 10 by default).
    const int MaxPasswordTries = 3;

    static readonly string dataDir = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "bd2-auto", "clone-desktop");
    static readonly string logPath = Path.Combine(dataDir, "viewer.log");
    // Read by the tool outside: "started", "running PID" or "failed WHY".
    static readonly string launchResultPath = Path.Combine(dataDir, "launch-result.txt");
    // Left by the tool in the clone when its run is done and 做完关闭分身 is on
    // (Leo 2026-11-08): end the clone as 「直接關掉」 or 「搬回桌面」 does.
    // Same name as END_REQUEST in clone_desktop.py.
    static readonly string endRequestPath = Path.Combine(dataDir, "end-request.txt");
    // Left just before the clone is signed out: the tool in it stops taking
    // pictures and takes the file away (YES-BD2 #210; clone_desktop.py
    // CLOSING_FILE).  The status file is written every second by that tool.
    static readonly string closingPath = Path.Combine(dataDir, "clone-closing.txt");
    static readonly string statusPath = Path.Combine(dataDir, "clone-status.json");

    internal static void Log(string message)
    {
        try { File.AppendAllText(logPath, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") + " " + HideAccount(message) + Environment.NewLine); }
        catch { }
    }

    // Players attach viewer.log to a public issue, and a Microsoft account's
    // e-mail stood in it whole (YES-BD2 #182). The first letter and the mail
    // service stay: enough to see a mistyped account.
    static readonly System.Text.RegularExpressions.Regex Email =
        new System.Text.RegularExpressions.Regex(@"([A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]*@([A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+)");

    internal static string HideAccount(string text)
    {
        return string.IsNullOrEmpty(text) ? text : Email.Replace(text, "$1***@$2");
    }

    // The lines older versions wrote are hidden too.  And the log never fills
    // the player's disk (Leo 2026-12-31): past 1 MB only its end stays.
    static void HideAccountInOldLog()
    {
        try
        {
            if (!File.Exists(logPath)) return;
            string text = File.ReadAllText(logPath);
            string hidden = text;
            if (hidden.Length > 1000000) hidden = hidden.Substring(hidden.IndexOf('\n', hidden.Length - 200000) + 1);
            hidden = HideAccount(hidden);
            if (hidden != text) File.WriteAllText(logPath, hidden);
        }
        catch { }
    }

    // The tool's language, written by clone_desktop.open_viewer() (zh_CN,
    // zh_TW, ...). The viewer's words are written in 繁中 and shown in 简中
    // when the tool is in 简中: a 简中 player could not read the sign-in
    // errors (player 2026-12-03). Without the file, Windows' own language.
    static readonly string languagePath = Path.Combine(dataDir, "language.txt");

    // 设置「最小化到托盘」, written by the tool (src/utils/tray_mode.py): there
    // while it is on. Read every poll, so a change reaches an open window.
    static readonly string trayPath = Path.Combine(dataDir, "tray-minimize.txt");
    // 设置「桌面分身画面更顺」, written by the tool (src/utils/clone_smooth.py):
    // there while it is on. Read before each connect.
    static readonly string smoothPath = Path.Combine(dataDir, "smooth-view.txt");
    // The first time only, the icon says where the window went.
    static readonly string trayTipPath = Path.Combine(dataDir, "tray-tip-shown.txt");
    static ITaskbarList taskbar;

    // false when Windows refused (the button then simply stays).
    static bool TaskbarButton(IntPtr hwnd, bool show)
    {
        try
        {
            if (taskbar == null)
            {
                var list = (ITaskbarList)new TaskbarListClass();
                list.HrInit();
                taskbar = list;
            }
            if (show) taskbar.AddTab(hwnd); else taskbar.DeleteTab(hwnd);
            return true;
        }
        catch (Exception ex) { Log("taskbar button failed: " + ex.Message); return false; }
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    static extern int LCMapStringEx(string locale, uint flags, string source, int sourceLength,
        StringBuilder destination, int destinationLength, IntPtr version, IntPtr reserved, IntPtr sortHandle);
    const uint LcmapSimplifiedChinese = 0x02000000;

    static bool? simplified;

    internal static bool Simplified()
    {
        if (simplified.HasValue) return simplified.Value;
        string name = "";
        try { if (File.Exists(languagePath)) name = File.ReadAllText(languagePath).Trim(); }
        catch { }
        if (name.Length == 0) name = System.Globalization.CultureInfo.CurrentUICulture.Name;
        name = name.Replace('_', '-');
        simplified = name.Equals("zh-CN", StringComparison.OrdinalIgnoreCase)
                     || name.Equals("zh-SG", StringComparison.OrdinalIgnoreCase)
                     || name.StartsWith("zh-Hans", StringComparison.OrdinalIgnoreCase);
        return simplified.Value;
    }

    // Taiwan words that 简中 Windows and players say differently (the names
    // of Windows' own settings first), changed before the characters are.
    static readonly string[,] MainlandWords =
    {
        { "設定", "設置" }, { "帳戶", "賬戶" }, { "帳號", "賬號" }, { "登入", "登錄" },
        { "變更密碼", "更改密碼" }, { "遠端", "遠程" }, { "重新開機", "重啟電腦" },
        { "資料夾", "文件夾" }, { "視窗", "窗口" }, { "圖示", "圖標" }, { "伺服器", "服務器" },
        { "網路", "網絡" }, { "連線", "連接" }, { "預設", "默認" },
        { "終端機（系統管理員）", "終端（管理員）" }, { "於", "于" },
    };

    // A player-facing text in the tool's language.
    internal static string Say(string text)
    {
        if (string.IsNullOrEmpty(text) || !Simplified()) return text;
        for (int i = 0; i < MainlandWords.GetLength(0); i++) text = text.Replace(MainlandWords[i, 0], MainlandWords[i, 1]);
        try
        {
            var converted = new StringBuilder(text.Length + 16);
            int length = LCMapStringEx("zh-CN", LcmapSimplifiedChinese, text, text.Length, converted, converted.Capacity,
                IntPtr.Zero, IntPtr.Zero, IntPtr.Zero);
            if (length > 0) return converted.ToString(0, length);
        }
        catch (Exception ex) { Log("simplified text failed: " + ex.Message); }
        return text;
    }

    // The clone's own message box, in the tool's language.
    static void Tell(string text, MessageBoxIcon icon = MessageBoxIcon.Warning)
    {
        MessageBox.Show(Say(text), Title, MessageBoxButtons.OK, icon);
    }

    static bool Enabled()
    {
        bool enabled;
        return WTSIsChildSessionsEnabled(out enabled) && enabled;
    }

    // The part of Windows' Remote Desktop service that takes the clone's
    // connection. It is not the Remote Desktop port: the clone goes through this
    // listener with Remote Desktop off, and without it every try ends after 16 s
    // with 516 while child sessions read as on and the service as running
    // (YES-BD2 #207; reproduced on Windows Server 2025 and Windows 11 25H2,
    // 2026-12-30). Enabled() only reads the setting, so it cannot tell.
    const string CloneListener = "7A78855482A04FA781DC";
    const int StateListen = 6;

    // "listening", "not listening", or "unknown" when Windows gives no list.
    // Every listener's name and state goes into names for the log.
    internal static string ListenerState(out string names)
    {
        names = "-";
        IntPtr list;
        int count;
        try
        {
            if (!WTSEnumerateSessionsW(IntPtr.Zero, 0, 1, out list, out count))
            {
                names = "error " + Marshal.GetLastWin32Error();
                return "unknown";
            }
        }
        catch (Exception ex) { names = ex.GetType().Name; return "unknown"; }
        var found = new StringBuilder();
        bool listening = false;
        int size = Marshal.SizeOf(typeof(SessionInfo));
        for (int i = 0; i < count; i++)
        {
            var info = (SessionInfo)Marshal.PtrToStructure(new IntPtr(list.ToInt64() + (long)i * size), typeof(SessionInfo));
            // Listeners are numbered from 65536; the rest are people's sessions.
            if (info.Id < 65536) continue;
            string name = Marshal.PtrToStringUni(info.Name);
            found.Append(name + "/" + info.State + " ");
            if (info.State == StateListen && string.Equals(name, CloneListener, StringComparison.OrdinalIgnoreCase)) listening = true;
        }
        WTSFreeMemory(list);
        if (found.Length > 0) names = found.ToString().Trim();
        return listening ? "listening" : "not listening";
    }

    // Child sessions read as on but nothing takes the clone's connection: off
    // and on again makes Windows start that part anew (turning on alone does
    // nothing while it already reads as on; all three measured, see above).
    // Only while there is no clone session, which turning off could end.
    internal static bool WakeListener()
    {
        string names;
        string state = ListenerState(out names);
        Log("clone listener: " + state + " (" + names + ")");
        if (state != "not listening") return false;
        uint id;
        if (WTSGetChildSessionId(out id) && id != 0 && id != uint.MaxValue)
        {
            Log("clone listener: left alone, clone session " + id + " is there");
            return false;
        }
        bool off = WTSEnableChildSessions(false);
        System.Threading.Thread.Sleep(1000);
        bool on = WTSEnableChildSessions(true);
        for (int i = 0; i < 20 && state != "listening"; i++)
        {
            System.Threading.Thread.Sleep(500);
            state = ListenerState(out names);
        }
        Log("clone listener: turned off (" + off + ") and on (" + on + "), now " + state + " (" + names + ")");
        return state == "listening";
    }

    // The Windows files that part is made of: a trimmed Windows without them
    // gives the same 516.
    static string SystemFile(string name)
    {
        try
        {
            string path = Path.Combine(Environment.SystemDirectory, name);
            if (!File.Exists(path)) return name + " missing";
            return name + " " + System.Diagnostics.FileVersionInfo.GetVersionInfo(path).ProductVersion;
        }
        catch (Exception ex) { return name + " (" + ex.GetType().Name + ")"; }
    }

    // The port the Remote Desktop listener uses (BetterGI reads it the same way).
    static int RdpPort()
    {
        try
        {
            using (var key = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp"))
            {
                object value = key == null ? null : key.GetValue("PortNumber");
                if (value is int && (int)value > 0) return (int)value;
            }
        }
        catch (Exception ex) { Log("rdp port: " + ex.Message); }
        return 3389;
    }

    // The account the clone signs in to: a Microsoft account signs in as
    // MicrosoftAccount\<email>, a local one as MACHINE\user.
    static string DefaultAccount()
    {
        try
        {
            using (var key = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\IdentityCRL\UserExtendedProperties"))
            {
                if (key != null)
                    foreach (string name in key.GetSubKeyNames())
                        if (name.Contains("@")) return "MicrosoftAccount\\" + name;
            }
        }
        catch { }
        // A company or school (domain) account is DOMAIN\\user; the PC name
        // only works for a local account.
        string domain = Environment.UserDomainName;
        return (string.IsNullOrEmpty(domain) ? Environment.MachineName : domain) + "\\" + Environment.UserName;
    }

    // What the player typed in the sign-in box, in the form Remote Desktop
    // understands. A bare e-mail on a PC that is not in a company domain is a
    // Microsoft account: sent without 「MicrosoftAccount\\」 Windows looks for
    // a company server for that e-mail and shows 「無法連接到本地安全機構」.
    // 「.\\user」 and a bare 「user」 are this PC's own account.
    internal static string NormalizeAccount(string account)
    {
        if (string.IsNullOrEmpty(account)) return account;
        account = account.Trim();
        bool inDomain = !string.Equals(Environment.UserDomainName, Environment.MachineName, StringComparison.OrdinalIgnoreCase);
        if (account.StartsWith(".\\")) return Environment.MachineName + account.Substring(1);
        if (account.IndexOf('\\') >= 0) return account;
        if (account.IndexOf('@') >= 0) return inDomain ? account : "MicrosoftAccount\\" + account;
        return (inDomain ? Environment.UserDomainName : Environment.MachineName) + "\\" + account;
    }

    // Windows' own answer for this account and password, asked only after the
    // clone refused the sign-in: Remote Desktop shows one vague box
    // (「出現身分驗證錯誤。無法連接到本地安全機構…」, player 2026-11-13) for
    // several different causes. 0 = Windows accepts them.
    internal static int CheckSignIn(string account, string password)
    {
        string domain = null, user = account ?? "";
        int slash = user.IndexOf('\\');
        if (slash >= 0) { domain = user.Substring(0, slash); user = user.Substring(slash + 1); }
        // A Microsoft account is checked by its e-mail alone.
        if (domain != null && domain.Equals("MicrosoftAccount", StringComparison.OrdinalIgnoreCase)) domain = null;
        IntPtr token;
        // 3 = network sign-in, the kind the clone does; 0 = default provider.
        if (LogonUser(user, domain, password, 3, 0, out token)) { CloseHandle(token); return 0; }
        return Marshal.GetLastWin32Error();
    }

    internal static bool IsMicrosoftAccount(string account)
    {
        return account != null && account.StartsWith("MicrosoftAccount\\", StringComparison.OrdinalIgnoreCase);
    }

    // A Microsoft account that only ever signs in to Windows with a PIN or
    // face has no password Windows can check on its own, and the clone's
    // sign-in (network level authentication, no PIN) is then refused with
    // Windows' 「你的凭据不工作」「登录没有成功」 box even though the
    // password is right (player 2026-11-30). Microsoft's own fix is
    // 「runas /u:MicrosoftAccount\<e-mail> winver」 with the password once:
    // an ordinary (interactive) sign-in that has Windows check the password
    // with Microsoft and keep it. This is the same sign-in, with the password
    // the player already gave the clone. 0 = Windows accepted it.
    internal static int RefreshMicrosoftPassword(string account, string password)
    {
        string user = account.Substring(account.IndexOf('\\') + 1);
        IntPtr token;
        // 2 = interactive sign-in, what runas does; same domain form as runas.
        if (LogonUser(user, "MicrosoftAccount", password, 2, 0, out token)) { CloseHandle(token); return 0; }
        int code = Marshal.GetLastWin32Error();
        // 1326 = wrong password: one try only, so a typo never locks the account.
        if (code == 1326) return code;
        if (LogonUser(user, null, password, 2, 0, out token)) { CloseHandle(token); return 0; }
        return Marshal.GetLastWin32Error();
    }

    // CheckSignIn's code in player words; null = no clear answer.
    internal static string SignInProblem(int code)
    {
        switch (code)
        {
            case 1326: return null;  // wrong account or password: the usual text
            case 1330: return "這個 Windows 帳號的密碼已經過期。\n請按 Ctrl+Alt+Del，選「變更密碼」換一組新密碼，再開桌面分身。";
            case 1907: return "Windows 要求這個帳號先換一組新密碼才能登入。\n請按 Ctrl+Alt+Del，選「變更密碼」換一組新密碼，再開桌面分身。";
            case 1327: return "Windows 不讓這個帳號用密碼從分身登入（常見原因是帳號沒有設密碼）。\n請到「設定 > 帳戶 > 登入選項 > 密碼」設一組密碼，再開桌面分身。";
            case 1331: return "這個 Windows 帳號被停用了，不能登入分身。";
            case 1793: return "這個 Windows 帳號已經過期，不能登入分身。";
            case 1909: return "密碼輸錯太多次，Windows 暫時鎖住這個帳號。\n請等 10 到 30 分鐘再開桌面分身，這次要打對密碼。";
            case 1311:
            case 1786:
            case 1787:
            case 1789:
                return "這台電腦用公司或學校的帳號登入，Windows 要先連到公司或學校的伺服器確認密碼，現在連不到。\n" +
                       "請連上公司或學校的網路（或 VPN）再開桌面分身；連不到的話請改用一般模式。";
            case 1385:
                return "Windows 的安全設定不讓這個帳號從分身登入（常見於公司或學校管理的電腦，或用過安全優化工具）。\n這台電腦不能用桌面分身，請改用一般模式。";
            default: return null;
        }
    }

    // Windows' answer for the typed password BEFORE the clone opens (player
    // 2026-12-03: 「輸啥都是直接進去然後就報錯」 — the box took any password,
    // the clone window opened and only then failed). A Microsoft account is
    // checked like runas (see RefreshMicrosoftPassword), any other one with
    // the network sign-in the clone itself does. 0 = Windows accepts them.
    internal static int CheckBeforeSignIn(string account, string password)
    {
        int code = IsMicrosoftAccount(account) ? RefreshMicrosoftPassword(account, password) : CheckSignIn(account, password);
        Log("password check before sign-in" + (IsMicrosoftAccount(account) ? " (as runas)" : "") + ": " +
            (code == 0 ? "accepted" : "error " + code));
        return code;
    }

    // A local account with no password at all: every typed password is
    // "wrong", and the old message only said 「帳號或密碼不對」. Windows
    // answers an empty password with 0, or 1327 when it lets an empty
    // password sign in only at the PC itself. Asked once, after Windows
    // refused the typed password.
    internal static bool HasNoPassword(string account)
    {
        // This PC's own accounts only: a Microsoft account has no empty
        // password to try, and a company server may lock after few tries.
        if (!account.StartsWith(Environment.MachineName + "\\", StringComparison.OrdinalIgnoreCase)) return false;
        int code = CheckSignIn(account, "");
        Log("empty password check: " + (code == 0 ? "accepted" : "error " + code));
        return code == 0 || code == 1327;
    }

    // Answers that already say the clone cannot sign in, so it is not opened:
    // the account itself is the problem, whatever Remote Desktop would do.
    // A Microsoft account's 1326 comes from the runas-style check, which is
    // not the clone's own sign-in: after the last try the clone still tries
    // it, as before (#653), so a right password Windows misjudged still works.
    internal static bool StopsBeforeSignIn(string account, int code)
    {
        switch (code)
        {
            case 1326: return !IsMicrosoftAccount(account);
            case 1330: case 1907: case 1331: case 1793: case 1909: return true;
            default: return false;
        }
    }

    internal const string NoPasswordText =
        "這個 Windows 帳號沒有設密碼，桌面分身沒辦法登入（Windows 不讓沒有密碼的帳號從分身登入）。\n" +
        "請到「設定 > 帳戶 > 登入選項 > 密碼」設一組密碼，再開桌面分身，登入框裡打這組新密碼。";

    // Windows said the account or password is wrong.
    internal static string WrongPasswordText(string account, bool fromSaved, string why = null)
    {
        return "登入桌面分身失敗：帳號或密碼不對。\n帳號：" + account +
               (why != null ? "\n\nWindows 的說明：" + why : "") +
               "\n\n登入框裡要打 Windows 帳號的密碼（用 Microsoft 帳號的是微軟密碼），不是 PIN；" +
               "\n或這個帳號設成只能用 Windows Hello 登入，可以到「設定 > 帳戶 > 登入選項」關掉「只允許 Windows Hello 登入」。" +
               (IsMicrosoftAccount(account)
                   ? "\n微軟帳號要打登入 account.microsoft.com 用的那組密碼，而且電腦要連得上網路；微軟帳號設成「無密碼帳戶」的話，要先到 account.microsoft.com 的「安全性」把密碼加回來。"
                   : "\n本機帳號要打開機登入時打的那組密碼。") +
               (fromSaved ? "\n記住的密碼已經不能用（可能改過密碼），已經刪掉，下次會再問一次。" : "") +
               "\n改好之後再打開一次桌面分身。";
    }

    // Credential boxes already open before the clone tried to sign in; any
    // other is the one Remote Desktop opened.
    internal static readonly System.Collections.Generic.HashSet<IntPtr> CredentialBoxesBefore =
        new System.Collections.Generic.HashSet<IntPtr>();

    static bool IsCredentialBox(IntPtr window, uint process, out string title)
    {
        title = null;
        var name = new StringBuilder(64);
        GetClassName(window, name, name.Capacity);
        if (name.ToString() != "Credential Dialog Xaml Host" || !IsWindowVisible(window)) return false;
        try
        {
            using (var broker = System.Diagnostics.Process.GetProcessById((int)process))
            {
                if (!broker.ProcessName.Equals("CredentialUIBroker", StringComparison.OrdinalIgnoreCase)) return false;
                if (broker.SessionId != System.Diagnostics.Process.GetCurrentProcess().SessionId) return false;
            }
        }
        catch { return false; }
        var text = new StringBuilder(256);
        GetWindowText(window, text, text.Capacity);
        title = text.ToString();
        return true;
    }

    internal static void NoteCredentialBoxes()
    {
        CredentialBoxesBefore.Clear();
        EnumWindows(delegate (IntPtr window, IntPtr data)
        {
            uint process;
            GetWindowThreadProcessId(window, out process);
            string title;
            if (IsCredentialBox(window, process, out title)) CredentialBoxesBefore.Add(window);
            return true;
        }, IntPtr.Zero);
    }

    // Remote Desktop's own error box (「遠端桌面連線」) stops everything until
    // it is closed and tells the player nothing they can act on. Its text goes
    // to the log, the box is closed, and the clone's own message says why.
    static string CloseRdpDialogs(IntPtr form, bool signingIn)
    {
        string found = null;
        uint self = (uint)System.Diagnostics.Process.GetCurrentProcess().Id;
        EnumWindows(delegate (IntPtr window, IntPtr data)
        {
            uint owner;
            GetWindowThreadProcessId(window, out owner);
            string boxTitle;
            if (signingIn && owner != self && !CredentialBoxesBefore.Contains(window) && IsCredentialBox(window, owner, out boxTitle))
            {
                // Windows' 「您的認證無效」 box, asking again for the password
                // over the clone window (live 2026-11-13): it belongs to
                // CredentialUIBroker, ignores WM_CLOSE and waits forever. Its
                // broker is stopped, which cancels it; the clone's message
                // then says what is wrong with the account.
                try
                {
                    using (var broker = System.Diagnostics.Process.GetProcessById((int)owner))
                    {
                        if (broker.ProcessName.Equals("CredentialUIBroker", StringComparison.OrdinalIgnoreCase))
                        {
                            Log("closed Windows sign-in box over the clone: " + boxTitle);
                            broker.Kill();
                            if (found == null) found = "Windows 說登入的帳號或密碼無效";
                        }
                    }
                }
                catch (Exception ex) { Log("Windows sign-in box not closed: " + ex.Message); }
                return true;
            }
            if (owner != self || window == form || !IsWindowVisible(window)) return true;
            var name = new StringBuilder(64);
            GetClassName(window, name, name.Capacity);
            if (name.ToString() != "#32770") return true;
            var caption = new StringBuilder(256);
            GetWindowText(window, caption, caption.Capacity);
            if (caption.ToString() == Title) return true;  // the clone's own message
            var text = new StringBuilder();
            EnumChildWindows(window, delegate (IntPtr child, IntPtr unused)
            {
                var childClass = new StringBuilder(64);
                GetClassName(child, childClass, childClass.Capacity);
                if (childClass.ToString() != "Static") return true;
                var line = new StringBuilder(1024);
                GetWindowText(child, line, line.Capacity);
                if (line.Length > 0) text.Append(text.Length > 0 ? " " : "").Append(line.ToString().Replace("\r", "").Replace("\n", " "));
                return true;
            }, IntPtr.Zero);
            string said = caption + "：" + text;
            Log("closed Remote Desktop box: " + said);
            if (found == null) found = text.ToString();
            PostMessage(window, 0x0010, IntPtr.Zero, IntPtr.Zero);  // WM_CLOSE
            return true;
        }, IntPtr.Zero);
        return found;
    }

    static bool ReadSaved(out string account, out string password)
    {
        account = password = null;
        IntPtr pointer;
        if (!CredRead(SavedTarget, CredTypeGeneric, 0, out pointer)) return false;
        try
        {
            var credential = (Credential)Marshal.PtrToStructure(pointer, typeof(Credential));
            if (credential.CredentialBlobSize <= 0 || string.IsNullOrEmpty(credential.UserName)) return false;
            account = credential.UserName;
            password = Marshal.PtrToStringUni(credential.CredentialBlob, credential.CredentialBlobSize / 2);
            return true;
        }
        finally { CredFree(pointer); }
    }

    static void Save(string account, string password)
    {
        IntPtr blob = Marshal.StringToCoTaskMemUni(password);
        try
        {
            var credential = new Credential
            {
                Type = CredTypeGeneric,
                TargetName = SavedTarget,
                Comment = "bd2-auto 桌面分身的登入密碼",
                CredentialBlobSize = password.Length * 2,
                CredentialBlob = blob,
                Persist = CredPersistLocalMachine,
                UserName = account,
            };
            Log(CredWrite(ref credential, 0) ? "password saved in Credential Manager" : "saving password failed, error " + Marshal.GetLastWin32Error());
        }
        finally { Marshal.ZeroFreeCoTaskMemUnicode(blob); }
    }

    internal static void ForgetSaved()
    {
        if (CredDelete(SavedTarget, CredTypeGeneric, 0)) Log("saved password deleted");
    }

    // What the sign-in box says above the password: which password it wants
    // for this account (players asked 「是電腦密碼還是什麼密碼？」, 2026-12-03).
    internal static string PasswordHint(string account)
    {
        if (IsMicrosoftAccount(NormalizeAccount(account)))
            return "這台電腦用 Microsoft 帳號登入：要打微軟帳號的密碼（登入 account.microsoft.com 用的那組），不是開機用的 PIN。";
        return "要打這個 Windows 帳號的密碼（開機登入時打的那組），不是 PIN。電腦沒設密碼的話，要先設一組才能用分身。";
    }

    // Windows' own sign-in box, plain user name and password (no PIN tile),
    // with a 「記住」 box. False when cancelled. authError 1326 asks again
    // after Windows said the password is wrong, with Windows' own red text.
    static bool PromptCredentials(IntPtr parent, ref string account, out string password, out bool save,
        int authError = 0, string note = null)
    {
        password = null;
        save = false;
        var info = new CredUiInfo
        {
            hwndParent = parent,
            pszCaptionText = Title,
            pszMessageText = Say((note != null ? note + "\n" : "") + PasswordHint(account) +
                                 "\n勾「記住」的話，下次開分身就不用再打。"),
        };
        info.cbSize = Marshal.SizeOf(typeof(CredUiInfo));
        int inSize = 0;
        IntPtr inBuffer = IntPtr.Zero;
        CredPackAuthenticationBuffer(CredPackGenericCredentials, account, "", IntPtr.Zero, ref inSize);
        if (inSize > 0)
        {
            inBuffer = Marshal.AllocCoTaskMem(inSize);
            if (!CredPackAuthenticationBuffer(CredPackGenericCredentials, account, "", inBuffer, ref inSize))
            {
                Marshal.FreeCoTaskMem(inBuffer);
                inBuffer = IntPtr.Zero;
                inSize = 0;
            }
        }
        uint package = 0;
        IntPtr outBuffer;
        uint outSize;
        bool saveBox = true;
        int result = CredUIPromptForWindowsCredentials(ref info, authError, ref package, inBuffer, (uint)inSize,
            out outBuffer, out outSize, ref saveBox, CreduiwinGeneric | CreduiwinCheckbox);
        if (inBuffer != IntPtr.Zero) Marshal.FreeCoTaskMem(inBuffer);
        if (result != 0)
        {
            Log("sign-in box closed, result " + result);  // 1223 = cancelled
            return false;
        }
        try
        {
            var user = new StringBuilder(1024);
            var domain = new StringBuilder(1024);
            var secret = new StringBuilder(1024);
            int userSize = user.Capacity, domainSize = domain.Capacity, secretSize = secret.Capacity;
            if (!CredUnPackAuthenticationBuffer(0, outBuffer, outSize, user, ref userSize, domain, ref domainSize, secret, ref secretSize))
            {
                Log("sign-in box: unpack failed, error " + Marshal.GetLastWin32Error());
                return false;
            }
            if (user.Length > 0)
                account = domain.Length > 0 ? domain + "\\" + user : user.ToString();
            password = secret.ToString();
            save = saveBox;
            if (password.Length == 0)
            {
                // Windows never lets an account without a password sign in to the clone.
                Log("sign-in box: empty password");
                Tell("分身要用 Windows 帳號的密碼登入，這次沒有打密碼。\n" +
                     "如果這個帳號本來就沒有設密碼，要先到「設定 > 帳戶 > 登入選項 > 密碼」加一個，才能用桌面分身。");
            }
            return password.Length > 0;
        }
        finally
        {
            Marshal.Copy(new byte[outSize], 0, outBuffer, (int)outSize);
            Marshal.FreeCoTaskMem(outBuffer);
        }
    }

    // Windows takes the clone's screen away first and ends the tool ~5 s later:
    // let it give the graphics card back before that.  At most 3 s.
    static void StopCaptureInClone()
    {
        try
        {
            if (!File.Exists(statusPath)) return;
            if ((DateTime.UtcNow - File.GetLastWriteTimeUtc(statusPath)).TotalSeconds > 5) return;
            File.WriteAllText(closingPath, "closing");
            for (int i = 0; i < 30 && File.Exists(closingPath); i++) System.Threading.Thread.Sleep(100);
            bool taken = !File.Exists(closingPath);
            if (!taken) File.Delete(closingPath);
            Log("capture in the clone stopped before the sign-out: " + taken);
        }
        catch (Exception ex) { Log("capture stop failed: " + ex.Message); }
    }

    static void SignOutChild(bool wait = false)
    {
        uint id;
        if (!WTSGetChildSessionId(out id) || id == 0 || id == uint.MaxValue)
        {
            Log("sign out: no child session");
            return;
        }
        StopCaptureInClone();
        Log("signing out child session " + id);
        var info = new System.Diagnostics.ProcessStartInfo("logoff", id.ToString()) { UseShellExecute = false, CreateNoWindow = true };
        using (var logoff = System.Diagnostics.Process.Start(info))
            if (wait && logoff != null) logoff.WaitForExit(15000);
    }

    // 搬回桌面: the game in the clone is gone after sign-out; open it again on
    // the user's desktop through Explorer, so it starts as a normal user even
    // when this viewer runs as Administrator.
    static void OpenOnDesktop(string uri)
    {
        System.Threading.Thread.Sleep(3000);
        Log("opening on the desktop: " + uri);
        System.Diagnostics.Process.Start("explorer.exe", "\"" + uri + "\"");
    }

    // X asks how to end the clone: 直接關掉 or 搬回桌面 (Leo, 2026-10-03).
    static string AskClose(Form owner, bool canMove)
    {
        string result = "cancel";
        using (var box = new Form
        {
            Text = Title, FormBorderStyle = FormBorderStyle.FixedDialog, StartPosition = FormStartPosition.CenterParent,
            MinimizeBox = false, MaximizeBox = false, ShowInTaskbar = false, ClientSize = new Size(440, 130),
        })
        {
            box.Controls.Add(new Label
            {
                Text = Say("要關掉桌面分身嗎？分身裡的遊戲和工具會一起關掉。\n" +
                           (canMove ? "「搬回桌面」會接著在你的桌面打開遊戲。" : "")),
                Location = new Point(16, 14), Size = new Size(410, 56),
            });
            int x = 16;
            Action<string, string> add = (label, value) =>
            {
                var button = new Button { Text = Say(label), Location = new Point(x, 84), Size = new Size(130, 30) };
                button.Click += delegate { result = value; box.Close(); };
                box.Controls.Add(button);
                x += 140;
            };
            add("直接關掉", "end");
            if (canMove) add("搬回桌面", "move");
            add("取消", "cancel");
            // Answered with a key (Alt+F4, Enter): the box stays until that key
            // is up.  Its down went to this desktop; with the box gone the up
            // goes into the clone, and this desktop reads the key as held from
            // then on (2K 2026-12-23, F4).  A key already stuck: not for ever.
            DateTime answered = DateTime.MinValue;
            using (var keys = new Timer { Interval = 20 })
            {
                keys.Tick += delegate { keys.Stop(); box.Close(); };
                box.FormClosing += (sender, e) =>
                {
                    if (answered == DateTime.MinValue) answered = DateTime.Now;
                    if (!InputWatch.KeyDown() || (DateTime.Now - answered).TotalSeconds > 3) return;
                    e.Cancel = true;
                    keys.Start();
                };
                box.ShowDialog(owner);
            }
        }
        Log("close asked: " + result);
        return result;
    }

    static bool IsElevated()
    {
        using (var identity = System.Security.Principal.WindowsIdentity.GetCurrent())
            return new System.Security.Principal.WindowsPrincipal(identity).IsInRole(
                System.Security.Principal.WindowsBuiltInRole.Administrator);
    }

    static void WriteLaunchResult(string text)
    {
        Log("launch: " + text);
        try { File.WriteAllText(launchResultPath, text, new UTF8Encoding(false)); }
        catch (Exception ex) { Log("launch result not written: " + ex.Message); }
    }

    // Starts EXE on the clone desktop as this same user, with no password,
    // through a one-off Task Scheduler task (BetterGI does the same in
    // Service/ChildSession/ChildSessionProcessLauncher.cs).
    static string LaunchInClone(string exe, string arguments, string directory)
    {
        uint id;
        if (!WTSGetChildSessionId(out id) || id == 0 || id == uint.MaxValue)
            return "failed 找不到桌面分身";
        foreach (var process in System.Diagnostics.Process.GetProcessesByName(Path.GetFileNameWithoutExtension(exe)))
        {
            using (process)
            {
                // Only this same program counts: another Python program the
                // player has open in the clone is also pythonw (YES-BD2 #110).
                // A path this viewer may not read (an elevated tool seen from a
                // viewer without Administrator) counts as the tool, as before,
                // so a second copy is not started.
                try
                {
                    if (process.SessionId != (int)id) continue;
                    string path = null;
                    try { path = process.MainModule.FileName; }
                    catch { }
                    if (path == null ||
                        string.Equals(Path.GetFullPath(path), Path.GetFullPath(exe), StringComparison.OrdinalIgnoreCase))
                        return "running " + process.Id;
                }
                catch { }
            }
        }
        Type type = Type.GetTypeFromProgID("Schedule.Service");
        if (type == null) return "failed 這台電腦沒有工作排程器";
        // 「started」 only says Task Scheduler took the task, not that the tool
        // is there.  4K 2026-12-08 (v0.5.33, installed tool, elevated viewer):
        // two presses logged 「started」 and no pythonw ever showed in the
        // clone, no log, no crash, no UAC; the same installed pythonw sent the
        // same way without Administrator ran at once (probe A/B, session 3).
        // So look for it, and when it is not there try the next way:
        //   1. as before (Administrator when this viewer has it)
        //   2. Administrator through cmd.exe /c (the way every 12-07 dev run
        //      came up in the clone)
        //   3. without Administrator (the tool there opens the game at its
        //      own level, #723; live 4K 12-06 run B)
        bool elevated = IsElevated();
        string name = Path.GetFileNameWithoutExtension(exe);
        if (StartInSession(type, exe, arguments, directory, id, elevated, name))
            return "started";
        if (elevated)
        {
            Log("launch: " + name + " not in the clone after " + ToolAppearSeconds + " s, trying through cmd.exe");
            string cmd = Path.Combine(Environment.SystemDirectory, "cmd.exe");
            if (StartInSession(type, cmd, "/c \"\"" + exe + "\" " + (arguments ?? "") + "\"", directory, id, true, name))
                return "started";
            Log("launch: still not in the clone, starting it without Administrator");
            if (StartInSession(type, exe, arguments, directory, id, false, name))
                return "started";
        }
        Log("launch: " + name + " never showed in the clone");
        return "failed 分身裡的工具沒有起來";
    }

    // How long a start may take to show up as a process in the clone (Task
    // Scheduler starts it in well under a second when it works).
    const int ToolAppearSeconds = 15;

    // A process named NAME in session ID that started after SINCE.
    static bool ToolAppeared(string name, uint id, DateTime since, int seconds)
    {
        DateTime until = DateTime.Now.AddSeconds(seconds);
        while (true)
        {
            foreach (var process in System.Diagnostics.Process.GetProcessesByName(name))
            {
                using (process)
                {
                    try
                    {
                        if (process.SessionId != (int)id) continue;
                        if (process.StartTime < since) continue;
                        Log("launch: up in the clone, pid " + process.Id);
                        return true;
                    }
                    catch { }
                }
            }
            if (DateTime.Now >= until) return false;
            System.Threading.Thread.Sleep(250);
        }
    }

    // One start of EXE in session ID through a one-off Task Scheduler task;
    // true when a process named TOOL showed there.  The task is kept until
    // then (or the wait is over) and deleted after; when nothing showed, its
    // state and last result go to viewer.log.
    static bool StartInSession(Type type, string exe, string arguments, string directory, uint id, bool elevated, string tool)
    {
        string taskName = "bd2-auto-clone-desktop-launch-" + Guid.NewGuid().ToString("N");
        string user;
        using (var identity = System.Security.Principal.WindowsIdentity.GetCurrent())
            user = identity.Name;
        dynamic scheduler = Activator.CreateInstance(type);
        scheduler.Connect();
        dynamic folder = scheduler.GetFolder("\\");
        dynamic task = scheduler.NewTask(0);
        task.RegistrationInfo.Author = "bd2-auto";
        task.RegistrationInfo.Description = "桌面分身：在分身裡打開工具（開完就刪）";
        task.Settings.Enabled = true;
        task.Settings.Hidden = true;
        task.Settings.AllowDemandStart = true;
        task.Settings.DisallowStartIfOnBatteries = false;
        task.Settings.StopIfGoingOnBatteries = false;
        task.Settings.ExecutionTimeLimit = "PT0S";
        // Task Scheduler starts programs below normal priority unless told otherwise.
        task.Settings.Priority = 4;
        task.Principal.UserId = user;
        task.Principal.LogonType = 3;  // TASK_LOGON_INTERACTIVE_TOKEN
        // The tool needs Administrator to start the game, and "Run as
        // administrator" does not work inside the clone, so an elevated viewer
        // starts it elevated (TASK_RUNLEVEL_HIGHEST) first.
        task.Principal.RunLevel = elevated ? 1 : 0;
        // The tool also says in its own log whether it got Administrator (#110).
        Log("launch: run level " + (elevated ? "highest" : "limited") + ", " + Path.GetFileName(exe) + ", args " + (arguments ?? ""));
        dynamic action = task.Actions.Create(0);  // TASK_ACTION_EXEC
        action.Path = exe;
        action.Arguments = arguments ?? "";
        if (!string.IsNullOrEmpty(directory)) action.WorkingDirectory = directory;
        dynamic registeredTask = folder.RegisterTaskDefinition(taskName, task, 2, user, null, 3, null);  // TASK_CREATE
        try
        {
            DateTime since = DateTime.Now.AddSeconds(-1);
            registeredTask.RunEx(null, 4, (int)id, null);  // TASK_RUN_USE_SESSION_ID
            // Not deleted at once: kept until the start showed (or not).
            if (ToolAppeared(tool, id, since, ToolAppearSeconds)) return true;
            try
            {
                Log("launch task: state " + registeredTask.State + ", last result 0x" +
                    ((int)registeredTask.LastTaskResult).ToString("X"));
            }
            catch { }
            return false;
        }
        finally
        {
            try { folder.DeleteTask(taskName, 0); }
            catch (Exception ex) { Log("launch task not deleted: " + ex.Message); }
        }
    }

    // Windows starts the user's startup programs on the clone at sign-in (it
    // ignores a Remote Desktop start program for a child session, live
    // 2026-10-03).  Close them in that session only, from the moment of
    // sign-in, for 2 minutes: Windows tells us each process start, so nothing
    // polls (Leo picked this over changing a Windows setting and found
    // frequent polling too much).  The list (Run keys and Startup folders) is
    // written by the tool.
    static readonly string StartupListFile = Path.Combine(dataDir, "startup-programs.txt");
    static readonly string StartupTaskListFile = Path.Combine(dataDir, "startup-tasks.txt");
    static int sweepGeneration;

    static void StartStartupSweep(uint session)
    {
        var programs = new System.Collections.Generic.HashSet<string>(StringComparer.OrdinalIgnoreCase);
        try
        {
            foreach (string line in File.ReadAllLines(StartupListFile))
                if (line.Trim().Length > 0) programs.Add(line.Trim());
        }
        catch (Exception ex) { Log("startup sweep: no list (" + ex.Message + ")"); return; }
        // Started by Task Scheduler at sign-in (e.g. Google Play Games Notifier,
        // which only shows error SE102 on the clone): their parent is svchost.
        var taskPrograms = new System.Collections.Generic.HashSet<string>(StringComparer.OrdinalIgnoreCase);
        try
        {
            foreach (string line in File.ReadAllLines(StartupTaskListFile))
                if (line.Trim().Length > 0) taskPrograms.Add(line.Trim());
        }
        catch { }
        if (programs.Count == 0 && taskPrograms.Count == 0) return;
        int generation = System.Threading.Interlocked.Increment(ref sweepGeneration);
        // Only what the sign-in started: a browser the game's launcher opens
        // (e.g. a Google login) is also on the list but must stay.  Children
        // of a closed one go too (Discord's updater starts Discord itself).
        var closed = new System.Collections.Generic.HashSet<int>();
        Func<int, int> parentOf = delegate (int pid)
        {
            try
            {
                using (var searcher = new System.Management.ManagementObjectSearcher(
                    "SELECT ParentProcessId FROM Win32_Process WHERE ProcessId=" + pid))
                    foreach (System.Management.ManagementObject row in searcher.Get())
                        return Convert.ToInt32(row["ParentProcessId"]);
            }
            catch { }
            return -1;
        };
        Func<int, string> commandLineOf = delegate (int pid)
        {
            try
            {
                using (var searcher = new System.Management.ManagementObjectSearcher(
                    "SELECT CommandLine FROM Win32_Process WHERE ProcessId=" + pid))
                    foreach (System.Management.ManagementObject row in searcher.Get())
                        return Convert.ToString(row["CommandLine"]) ?? "";
            }
            catch { }
            return "";
        };
        Func<int, bool, bool> startedBySignIn =delegate (int parent, bool fromTask)
        {
            if (parent <= 0) return false;
            lock (closed) if (closed.Contains(parent)) return true;
            try
            {
                using (var p = System.Diagnostics.Process.GetProcessById(parent))
                {
                    string name = p.ProcessName.ToLowerInvariant();
                    if (name == "explorer" || name == "userinit") return true;
                    return fromTask && (name == "svchost" || name == "taskhostw");
                }
            }
            catch { return false; }
        };
        Action<int, int> check = delegate (int pid, int parent)
        {
            try
            {
                using (var process = System.Diagnostics.Process.GetProcessById(pid))
                {
                    if (process.SessionId != (int)session) return;
                    bool child;
                    lock (closed) child = closed.Contains(parent);
                    string path = process.MainModule.FileName;
                    bool fromTask = taskPrograms.Contains(path);
                    if (!child && !programs.Contains(path) && !fromTask) return;
                    if (parent < 0) parent = parentOf(pid);
                    if (!startedBySignIn(parent, fromTask)) return;
                    // The game's own start (Play Games' bootstrapper with a
                    // googleplaygames:// link) is the same exe as its sign-in task.
                    if (fromTask && commandLineOf(pid).Contains("://")) return;
                    lock (closed) closed.Add(pid);
                    Log("startup sweep: closing " + Path.GetFileName(path) + " in session " + session);
                    var kill = new System.Diagnostics.ProcessStartInfo("taskkill", "/T /F /PID " + pid)
                    { UseShellExecute = false, CreateNoWindow = true };
                    System.Diagnostics.Process.Start(kill);
                }
            }
            catch { }
        };
        var thread = new System.Threading.Thread(delegate ()
        {
            // Win32_ProcessStartTrace is instant but needs admin; a column list
            // there is rejected ("Invalid parameter", live 2026-10-04), so SELECT *.
            // Without admin, Win32_Process creation events (polled each second).
            System.Management.ManagementEventWatcher watcher = null;
            try
            {
                watcher = new System.Management.ManagementEventWatcher(
                    new System.Management.WqlEventQuery("SELECT * FROM Win32_ProcessStartTrace"));
                watcher.EventArrived += delegate (object sender, System.Management.EventArrivedEventArgs e)
                {
                    try
                    {
                        if (Convert.ToInt32(e.NewEvent["SessionID"]) == (int)session)
                            check(Convert.ToInt32(e.NewEvent["ProcessID"]),
                                  Convert.ToInt32(e.NewEvent["ParentProcessID"]));
                    }
                    catch { }
                };
                watcher.Start();
            }
            catch (Exception ex)
            {
                if (watcher != null) { try { watcher.Dispose(); } catch { } }
                watcher = null;
                Log("startup sweep: start trace unavailable (" + ex.Message + "), polling creations");
                try
                {
                    watcher = new System.Management.ManagementEventWatcher(
                        new System.Management.WqlEventQuery(
                            "SELECT * FROM __InstanceCreationEvent WITHIN 1 WHERE TargetInstance ISA 'Win32_Process'"));
                    watcher.EventArrived += delegate (object sender, System.Management.EventArrivedEventArgs e)
                    {
                        try
                        {
                            var target = (System.Management.ManagementBaseObject)e.NewEvent["TargetInstance"];
                            if (Convert.ToInt32(target["SessionId"]) == (int)session)
                                check(Convert.ToInt32(target["ProcessId"]),
                                      Convert.ToInt32(target["ParentProcessId"]));
                        }
                        catch { }
                    };
                    watcher.Start();
                }
                catch (Exception ex2)
                {
                    watcher = null;
                    Log("startup sweep: no process-start events (" + ex2.Message + ")");
                }
            }
            // Whatever started before the watcher was listening.
            foreach (var process in System.Diagnostics.Process.GetProcesses())
            {
                int pid = process.Id;
                process.Dispose();
                check(pid, -1);
            }
            DateTime start = DateTime.Now;
            while (generation == sweepGeneration && (DateTime.Now - start).TotalSeconds < 300)
                System.Threading.Thread.Sleep(1000);
            if (watcher != null)
            {
                try { watcher.Stop(); watcher.Dispose(); } catch { }
            }
            Log("startup sweep: done");
        });
        thread.IsBackground = true;
        thread.Start();
    }

    static void LaunchOnce(string exe, string arguments, string directory, NotifyIcon tray)
    {
        string result;
        try { result = LaunchInClone(exe, arguments, directory); }
        catch (Exception ex) { result = "failed " + ex.Message; }
        WriteLaunchResult(result);
        if (result.StartsWith("failed") && tray != null)
            tray.ShowBalloonTip(8000, Title, Say("沒辦法在分身裡自動打開工具，請在分身裡自己打開。"), ToolTipIcon.Warning);
    }

    // Disconnect codes that mean the clone could not be reached at all, so no
    // sign-in was tried and the password is not the problem: 260 / 1288 name
    // lookup, 264 timeout, 516 connect failed, 520 host not found, 772 / 1028 /
    // 2308 connection dropped. Same list as CONNECT_FAILURES in clone_desktop.py.
    // A player got 516 with Windows' text about remote access being off and the
    // PC being off (B站 2026-10-14), and the old message only talked about the
    // password.
    static readonly int[] ConnectFailures = { 260, 264, 516, 520, 772, 1028, 1288, 2308 };

    internal static bool IsConnectFailure(int reason)
    {
        return Array.IndexOf(ConnectFailures, reason) >= 0;
    }

    // What Windows says about a clone that could not be reached. Two players
    // (B站 2026-10-14, YES-BD2 #182) got 516 with the service running and the
    // password accepted, and their logs held nothing to find the cause with.
    // Only read, never changed; every part on its own, so one that fails does
    // not lose the rest.
    static void LogConnectFacts(DateTime since)
    {
        const string windows = @"SOFTWARE\Microsoft\Windows NT\CurrentVersion";
        const string server = @"SYSTEM\CurrentControlSet\Control\Terminal Server";
        const string policy = @"SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services";
        Log("facts: windows " + Hklm(windows, "EditionID") + " " + Hklm(windows, "DisplayVersion") + " " +
            Hklm(windows, "CurrentBuild") + "." + Hklm(windows, "UBR"));
        Log("facts: child sessions " + Enabled() + ", port " + RdpPort() +
            ", dll " + Hklm(@"SYSTEM\CurrentControlSet\Services\TermService\Parameters", "ServiceDll"));
        string listeners;
        string listener = ListenerState(out listeners);
        Log("facts: clone listener " + listener + " (" + listeners + "), " + SystemFile("rdpcorets.dll") + ", " +
            SystemFile("termsrv.dll") + ", " + SystemFile("rdpserverbase.dll") + ", " + SystemFile("rdpbase.dll"));
        Log("facts: fDenyTSConnections " + Hklm(server, "fDenyTSConnections") + ", fSingleSessionPerUser " + Hklm(server, "fSingleSessionPerUser") +
            ", listener fEnableWinStation " + Hklm(server + @"\WinStations\RDP-Tcp", "fEnableWinStation") +
            ", SecurityLayer " + Hklm(server + @"\WinStations\RDP-Tcp", "SecurityLayer"));
        Log("facts: policy " + HklmValues(policy));
        foreach (string name in new[] { "TermService", "UmRdpService", "SessionEnv" })
        {
            try
            {
                using (var service = new System.Management.ManagementObject("Win32_Service.Name='" + name + "'"))
                {
                    service.Get();
                    Log("facts: service " + name + " " + service["StartMode"] + ", " + service["State"]);
                }
            }
            catch (Exception ex) { Log("facts: service " + name + ": " + ex.Message); }
        }
        foreach (string channel in new[]
        {
            "Microsoft-Windows-TerminalServices-LocalSessionManager/Operational",
            "Microsoft-Windows-TerminalServices-RemoteConnectionManager/Operational",
            "Microsoft-Windows-RemoteDesktopServices-RdpCoreTS/Operational",
            "Microsoft-Windows-TerminalServices-RDPClient/Operational",
        })
            LogEvents(channel, since);
    }

    static string Hklm(string path, string name)
    {
        try
        {
            using (var key = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(path))
            {
                object value = key == null ? null : key.GetValue(name);
                return value == null ? "-" : Convert.ToString(value);
            }
        }
        catch (Exception ex) { return "(" + ex.GetType().Name + ")"; }
    }

    static string HklmValues(string path)
    {
        try
        {
            using (var key = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(path))
            {
                if (key == null) return "-";
                var found = new StringBuilder();
                foreach (string name in key.GetValueNames())
                    if (key.GetValue(name) is int) found.Append(name + "=" + key.GetValue(name) + " ");
                return found.Length == 0 ? "-" : found.ToString().Trim();
            }
        }
        catch (Exception ex) { return "(" + ex.GetType().Name + ")"; }
    }

    // Windows' own Remote Desktop events since the connection began, newest
    // 12 a channel, without the PC's, the domain's and the user's name
    // (nor its hash or SID).
    static void LogEvents(string channel, DateTime since)
    {
        string shortName = channel.Substring(channel.IndexOf("-Windows-") + 9).Replace("/Operational", "");
        try
        {
            string when = since.ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ss.000Z", System.Globalization.CultureInfo.InvariantCulture);
            var query = new System.Diagnostics.Eventing.Reader.EventLogQuery(channel,
                System.Diagnostics.Eventing.Reader.PathType.LogName, "*[System[TimeCreated[@SystemTime>='" + when + "']]]")
                { ReverseDirection = true };
            using (var reader = new System.Diagnostics.Eventing.Reader.EventLogReader(query))
            {
                for (int i = 0; i < 12; i++)
                {
                    using (var record = reader.ReadEvent())
                    {
                        if (record == null)
                        {
                            if (i == 0) Log("event " + shortName + ": none");
                            break;
                        }
                        string text = null;
                        try { text = record.FormatDescription(); } catch { }
                        Log("event " + shortName + " " + record.Id + " " +
                            (record.TimeCreated.HasValue ? record.TimeCreated.Value.ToString("HH:mm:ss.fff") : "") + " " + EventText(text));
                    }
                }
            }
        }
        catch (Exception ex) { Log("event " + shortName + ": " + ex.Message); }
    }

    internal static string EventText(string text)
    {
        if (string.IsNullOrEmpty(text)) return "";
        text = System.Text.RegularExpressions.Regex.Replace(text, @"\s+", " ").Trim();
        // Event 1029 writes the user name's SHA256: a short name can be guessed
        // back from it. A SID names the account too (live 2K 2026-12-25).
        text = System.Text.RegularExpressions.Regex.Replace(text, @"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{43}=", "***");
        text = System.Text.RegularExpressions.Regex.Replace(text, @"S-1-5-21(-\d+)+", "S-1-5-21-***");
        foreach (string name in new[] { Environment.UserName, Environment.MachineName, Environment.UserDomainName })
            if (!string.IsNullOrEmpty(name))
                text = System.Text.RegularExpressions.Regex.Replace(text,
                    @"(?<!\w)" + System.Text.RegularExpressions.Regex.Escape(name) + @"(?!\w)", "***",
                    System.Text.RegularExpressions.RegexOptions.IgnoreCase);
        return text.Length > 300 ? text.Substring(0, 300) : text;
    }

    // The clone is a Remote Desktop session of this PC to itself, so it needs
    // Windows' 「遠端桌面服務」 (TermService). Optimisers and trimmed Windows
    // builds stop, disable or remove it. Started here when it is only stopped
    // (the viewer runs as Administrator; this lets no other PC in, Remote
    // Desktop itself stays off). Returns what to tell the player, or null.
    static string CheckRemoteDesktopService()
    {
        try
        {
            using (var service = new System.Management.ManagementObject("Win32_Service.Name='TermService'"))
            {
                service.Get();
                string mode = Convert.ToString(service["StartMode"]);
                string state = Convert.ToString(service["State"]);
                Log("remote desktop service: " + mode + ", " + state);
                if (mode == "Disabled")
                    return "Windows 的「遠端桌面服務」被停用了，分身要靠它開第二個桌面。\n" +
                           "請回到工具按「在桌面分身跑」，再按「幫我打開」。";
                if (state != "Running")
                {
                    object code = service.InvokeMethod("StartService", null);
                    Log("start remote desktop service => " + code);
                    for (int i = 0; i < 20; i++)
                    {
                        System.Threading.Thread.Sleep(500);
                        service.Get();
                        if (Convert.ToString(service["State"]) == "Running") break;
                    }
                    Log("remote desktop service now " + service["State"]);
                }
            }
        }
        catch (System.Management.ManagementException ex)
        {
            Log("remote desktop service: " + ex.ErrorCode + " " + ex.Message);
            if (ex.ErrorCode == System.Management.ManagementStatus.NotFound)
                return "這台電腦沒有 Windows 的「遠端桌面服務」，不能用桌面分身。\n" +
                       "常見於精簡版 Windows，或用過系統優化／精簡工具。請改用一般模式。";
        }
        catch (Exception ex) { Log("remote desktop service check failed: " + ex.Message); }
        return null;
    }

    // Windows' own words for the last disconnect, for the log and the
    // first-logon error message.
    static string Describe(dynamic ocx, int reason)
    {
        if (reason < 0) return "（沒有收到原因）";
        uint extended = 0;
        try { extended = (uint)(int)ocx.ExtendedDisconnectReason; } catch { }
        try
        {
            string text = ocx.GetErrorDescription((uint)reason, extended);
            return text + "（代碼 " + reason + "／" + extended + "）";
        }
        catch (Exception ex) { return "代碼 " + reason + "／" + extended + "（" + ex.Message + "）"; }
    }

    [STAThread]
    static int Main(string[] args)
    {
        Directory.CreateDirectory(dataDir);
        string command = args.Length > 0 ? args[0] : "";
        if (command == "-check")
        {
            bool enabled = Enabled();
            Log("check: child sessions enabled = " + enabled);
            return enabled ? 0 : 1;
        }
        if (command == "-enable" || command == "-disable")
        {
            bool want = command == "-enable";
            bool ok = WTSEnableChildSessions(want);
            int error = Marshal.GetLastWin32Error();
            bool enabled = Enabled();
            Log("WTSEnableChildSessions(" + want + ") => " + ok + " (error " + error + "), enabled now = " + enabled);
            return enabled == want ? 0 : 1;
        }
        string account = null, launchExe = null, launchArgs = "", launchDir = null, moveUri = null;
        for (int i = 0; i < args.Length; i += 2)
        {
            if (i + 1 >= args.Length)
            {
                MessageBox.Show(Say("參數少了值：") + args[i], Title);
                return 2;
            }
            if (args[i] == "-user") account = args[i + 1];
            else if (args[i] == "-launch") launchExe = args[i + 1];
            else if (args[i] == "-args") launchArgs = args[i + 1];
            else if (args[i] == "-cwd") launchDir = args[i + 1];
            else if (args[i] == "-move") moveUri = args[i + 1];
            else
            {
                MessageBox.Show(Say("不認得的參數：") + args[i], Title);
                return 2;
            }
        }

        bool firstInstance;
        using (var single = new System.Threading.Mutex(true, "Local\\bd2-auto-clone-desktop", out firstInstance))
        {
            if (!firstInstance)
            {
                // The clone is already signed in: start the tool there if it is not running.
                // From the tool's start button the task just goes on there, so
                // no message (Leo 2026-10-07); opened by hand, say where it is.
                if (launchExe != null) LaunchOnce(launchExe, launchArgs, launchDir, null);
                else MessageBox.Show(Say("桌面分身已經開著了（看右下角的圖示）。"), Title);
                return 1;
            }
            HideAccountInOldLog();
            return Run(account, launchExe, launchArgs, launchDir, moveUri);
        }
    }

    static int Run(string account, string launchExe, string launchArgs, string launchDir, string moveUri)
    {
        if (!Enabled())
        {
            MessageBox.Show(Say("桌面分身還沒開啟。\n請先執行一次 tools\\clone_desktop\\setup.ps1。"), Title);
            return 1;
        }
        Application.EnableVisualStyles();
        string serviceProblem = CheckRemoteDesktopService();
        if (serviceProblem != null)
        {
            if (launchExe != null) WriteLaunchResult("failed 遠端桌面服務不能用");
            Tell(serviceProblem);
            return 1;
        }
        string password = null;
        bool fromSaved = false, saveAfterLogin = false, savedRefused = false, noPassword = false;
        string savedAccount, savedPassword;
        // Windows' answer for the password, asked before the clone opens.
        int preCheck = -1;
        if (ReadSaved(out savedAccount, out savedPassword))
        {
            if (account == null) account = savedAccount;
            preCheck = CheckBeforeSignIn(NormalizeAccount(account), savedPassword);
            if (preCheck == 1326 && !IsMicrosoftAccount(NormalizeAccount(account)))
            {
                // Changed since it was saved: ask again instead of failing.
                Log("saved password refused by Windows, asking again");
                ForgetSaved();
                savedRefused = true;
            }
            else
            {
                fromSaved = true;
                password = savedPassword;
            }
        }
        if (password == null)
        {
            if (account == null) account = DefaultAccount();
            int authError = 0;
            string note = savedRefused ? "記住的密碼已經不能用了（可能改過密碼），請再打一次。" : null;
            for (int tries = 1; ; tries++)
            {
                if (!PromptCredentials(IntPtr.Zero, ref account, out password, out saveAfterLogin, authError, note))
                {
                    if (launchExe != null) WriteLaunchResult("failed 沒有輸入密碼");
                    return 1;
                }
                string target = NormalizeAccount(account);
                preCheck = CheckBeforeSignIn(target, password);
                if (preCheck != 1326) break;
                // Every password is wrong for an account without one.
                if (tries == 1 && HasNoPassword(target)) { noPassword = true; break; }
                // A few tries only: wrong passwords can lock the account.
                if (tries >= MaxPasswordTries) break;
                authError = 1326;
                note = "密碼不對，請再打一次（第 " + (tries + 1) + " 次，共 " + MaxPasswordTries + " 次）。";
            }
        }
        string typed = account;
        account = NormalizeAccount(account);
        Log("viewer start, user " + account + (typed != account ? " (typed " + typed + ")" : "") + (fromSaved ? " (saved password)" : ""));
        if (noPassword || StopsBeforeSignIn(account, preCheck))
        {
            // Windows already said the clone cannot sign in with these: say
            // why now, without opening a clone window that only fails.
            Log("not opening the clone, sign-in check error " + preCheck + (noPassword ? " (account has no password)" : ""));
            if (launchExe != null) WriteLaunchResult("failed 沒有登入分身");
            Tell(noPassword ? NoPasswordText
                 : preCheck == 1326 ? WrongPasswordText(account, false)
                 : "登入桌面分身失敗。\n\n" + SignInProblem(preCheck) + "\n帳號：" + account);
            return 1;
        }
        var form = new Form { Text = Title + Say("（連線中）"), Width = 1360, Height = 820 };
        Icon icon = SystemIcons.Application;
        try { icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
        form.Icon = icon;
        form.Show();
        form.Activate();
        var tray = new NotifyIcon { Icon = icon, Visible = true, Text = Title };

        var rdp = new RdpBox { Dock = DockStyle.Fill };
        form.Controls.Add(rdp);
        rdp.CreateControl();
        dynamic ocx = rdp.Ocx;

        bool closingForReal = false;
        bool wantReconnect = true;
        bool everConnected = false;
        bool launchPending = launchExe != null;
        DateTime connectedSince = DateTime.MaxValue;
        bool sweepStarted = false;
        int failedReconnects = 0;
        int last = -1;
        DateTime lastAttempt = DateTime.Now;
        string rdpBoxText = null;
        // A Microsoft account was checked like runas just above: retry that
        // once after a refused sign-in only when it was accepted.
        bool microsoftRetried = !(IsMicrosoftAccount(account) && preCheck == 0);
        int microsoftCheck = IsMicrosoftAccount(account) ? preCheck : -1;
        var timer = new Timer { Interval = 2000 };
        bool smoothAsked = false;

        bool listenerWoken = false;

        Action connect = delegate
        {
            lastAttempt = DateTime.Now;
            NoteCredentialBoxes();
            try
            {
                ocx.Server = "localhost";
                ocx.UserName = account;
                ocx.AdvancedSettings2.ClearTextPassword = password;
                try { ocx.AdvancedSettings2.RDPPort = RdpPort(); } catch { }
                ocx.DesktopWidth = DesktopWidth;
                ocx.DesktopHeight = DesktopHeight;
                try { ocx.AdvancedSettings2.SmartSizing = true; } catch { }
                // Reconnecting must not pull the keyboard away from what the user is doing.
                try { ocx.AdvancedSettings2.GrabFocusOnConnect = false; } catch { }
                try { ocx.ColorDepth = 32; } catch { }
                // Alt+Tab and other Windows keys go into the clone while its window has focus (as BetterGI).
                try { ocx.SecuredSettings2.KeyboardHookMode = 1; } catch { }
                try { ocx.AdvancedSettings7.EnableCredSspSupport = true; } catch { }
                object yes = true;
                ((IMsRdpExtendedSettings)rdp.Ocx).put_Property("ConnectToChildSession", ref yes);
                // Share the picture's memory with the clone instead of encoding
                // and decoding each picture (this PC connects to itself). Left
                // alone unless the setting is, or was, on. Windows refusing it
                // only means the usual way.
                bool smooth = File.Exists(smoothPath);
                if (smooth || smoothAsked)
                {
                    try
                    {
                        object share = smooth;
                        ((IMsRdpExtendedSettings)rdp.Ocx).put_Property("EnableFrameBufferRedirection", ref share);
                        smoothAsked = smooth;
                        Log("smooth view: " + (smooth ? "on" : "off"));
                    }
                    catch (Exception ex) { Log("smooth view refused: " + ex.Message); }
                }
                Log("connecting");
                ocx.Connect();
            }
            catch (Exception ex) { Log("connect failed: " + ex.Message); }
        };

        Action show = delegate { form.Show(); form.WindowState = FormWindowState.Normal; form.Activate(); };
        // 最小化到托盘: no taskbar button while minimised with the setting on.
        bool tabHidden = false;
        Action followTray = delegate
        {
            if (form.WindowState == FormWindowState.Minimized && File.Exists(trayPath))
            {
                if (!TaskbarButton(form.Handle, false)) return;
                if (!tabHidden)
                {
                    tabHidden = true;
                    Log("window minimised to the tray");
                    if (!File.Exists(trayTipPath))
                    {
                        try { File.WriteAllText(trayTipPath, "1"); } catch { }
                        tray.ShowBalloonTip(5000, Title, Say("桌面分身縮到右下角了，分身會繼續跑。點一下這個圖示就能打開。"), ToolTipIcon.Info);
                    }
                }
            }
            else if (tabHidden)
            {
                tabHidden = false;
                TaskbarButton(form.Handle, true);
                Log("window back on the taskbar");
            }
        };
        form.Resize += delegate
        {
            try { followTray(); } catch (Exception ex) { Log("tray failed: " + ex.Message); }
        };
        var menu = new ContextMenuStrip();
        menu.Items.Add(Say("顯示"), null, delegate { show(); });
        menu.Items.Add(Say("重新連線"), null, delegate
        {
            Log("manual reconnect");
            failedReconnects = 0;
            wantReconnect = true;
            lastAttempt = DateTime.MinValue;
            try { if ((int)ocx.Connected != 0) ocx.Disconnect(); } catch { }
        });
        menu.Items.Add(Say("結束分身（遊戲和工具一起關）"), null, delegate { form.Close(); });
        tray.ContextMenuStrip = menu;
        tray.DoubleClick += delegate { show(); };
        // One click opens it too (it may have no taskbar button, 最小化到托盘).
        tray.MouseClick += (sender, e) => { if (e.Button == MouseButtons.Left) show(); };
        tray.BalloonTipClicked += delegate { show(); };

        var inputTimer = new Timer { Interval = InputWatch.FastLookMs };
        Action watchInput = delegate
        {
            try { InputWatch.Look(form); }
            catch (Exception ex) { Log("input watch failed: " + ex.Message); }
        };
        Action stopInput = delegate
        {
            inputTimer.Stop();
            InputWatch.StopKeys();
        };

        form.FormClosing += (sender, e) =>
        {
            // Closing always ends the clone, so nothing is left running in it (Leo, 2026-10-03).
            if (!closingForReal)
            {
                string answer = e.CloseReason == CloseReason.UserClosing ? AskClose(form, moveUri != null) : "end";
                if (answer == "cancel") { e.Cancel = true; return; }
                // Signing out takes seconds: no hook on this busy thread meanwhile.
                stopInput();
                try
                {
                    SignOutChild(answer == "move");
                    if (answer == "move") OpenOnDesktop(moveUri);
                }
                catch (Exception ex) { Log("close failed: " + ex.Message); }
            }
            wantReconnect = false;
            stopInput();
            timer.Stop();
            tray.Visible = false;
            if (launchPending) { launchPending = false; WriteLaunchResult("failed 分身視窗在登入前關掉了"); }
            Log("viewer closing (" + e.CloseReason + ")");
        };

        form.Activated += delegate { watchInput(); };
        inputTimer.Tick += delegate { watchInput(); };
        inputTimer.Start();
        timer.Tick += delegate
        {
            try
            {
                InputWatch.LookAtCapture(form);
            }
            catch (Exception ex) { Log("mouse watch failed: " + ex.Message); }
            try
            {
                if (!closingForReal && File.Exists(endRequestPath))
                {
                    // "end" = 直接關掉, "move" = 搬回桌面 (Leo 2026-11-08), as the X asks.
                    string asked = "end";
                    try { asked = File.ReadAllText(endRequestPath).Trim(); } catch { }
                    try { File.Delete(endRequestPath); } catch { }
                    bool move = asked == "move" && moveUri != null;
                    Log("end asked by the tool in the clone: " + asked);
                    closingForReal = true;
                    stopInput();
                    try
                    {
                        SignOutChild(move);
                        if (move) OpenOnDesktop(moveUri);
                    }
                    catch (Exception ex) { Log("close failed: " + ex.Message); }
                    form.Close();
                    return;
                }
                // While the first sign-in is still going (state 2), Windows
                // may ask again for the password in its own box. Elevated,
                // that box has no owner (live 2026-11-13), so it is found by
                // its class, process and session, and only if it is new.
                // Again every poll: the setting may have changed, and Windows
                // puts every button back when Explorer restarts.
                followTray();
                string boxText = CloseRdpDialogs(form.Handle, !everConnected && last == 2);
                if (boxText != null) rdpBoxText = boxText;
                int state = (int)ocx.Connected;  // 0 disconnected, 1 connected, 2 connecting
                if (state != last)
                {
                    string extra = "";
                    if (state == 0)
                        extra = " " + Describe(ocx, rdp.Sink.DisconnectReason);
                    if (state == 1)
                    {
                        uint id;
                        if (WTSGetChildSessionId(out id)) extra = " child_session=" + id;
                    }
                    Log("state " + last + " -> " + state + extra);
                    last = state;
                    form.Text = Title + Say(state == 1 ? "（縮到最小也會繼續跑）" : state == 2 ? "（連線中）" : "（沒有連線）");
                }
                if (state == 1)
                {
                    failedReconnects = 0;
                    // Connected means Windows accepted the sign-in (network level authentication).
                    everConnected = true;
                    if (saveAfterLogin)
                    {
                        // Only a password that worked is kept.
                        saveAfterLogin = false;
                        Save(account, password);
                    }
                    if (connectedSince == DateTime.MaxValue)
                    {
                        connectedSince = DateTime.Now;
                        sweepStarted = false;
                    }
                    // Windows can name the clone's session a moment after it
                    // says connected (2K viewer.log 2026-12-04: 3 of 4 sign-ins
                    // logged no child_session and no sweep), so look again on
                    // each tick of the first minute instead of only once.
                    if (!sweepStarted && (DateTime.Now - connectedSince).TotalSeconds < 60)
                    {
                        uint sweepSession;
                        if (WTSGetChildSessionId(out sweepSession) && sweepSession != 0 && sweepSession != uint.MaxValue)
                        {
                            sweepStarted = true;
                            Log("startup sweep: start, session " + sweepSession);
                            StartStartupSweep(sweepSession);
                        }
                    }
                    // Give the clone's desktop a few seconds after sign-in before starting the tool.
                    DateTime login = rdp.Sink.LoginTime;
                    if (launchPending && ((login != DateTime.MinValue && (DateTime.Now - login).TotalSeconds >= 3)
                                          || (DateTime.Now - connectedSince).TotalSeconds >= 20))
                    {
                        launchPending = false;
                        LaunchOnce(launchExe, launchArgs, launchDir, tray);
                    }
                }
                else connectedSince = DateTime.MaxValue;
                if (state != 0 || !wantReconnect || (DateTime.Now - lastAttempt).TotalSeconds < 5) return;
                if (!everConnected)
                {
                    wantReconnect = false;
                    int reason = rdp.Sink.DisconnectReason;
                    string why = Describe(ocx, reason);
                    Log("first logon failed, not retrying: " + why);
                    if (IsConnectFailure(reason))
                    {
                        // Once: Windows' own part for the clone is not running
                        // (YES-BD2 #207), start it anew and connect again.
                        if (!listenerWoken)
                        {
                            listenerWoken = true;
                            if (WakeListener())
                            {
                                wantReconnect = true;
                                connect();
                                return;
                            }
                        }
                        string listenerNames;
                        bool noListener = ListenerState(out listenerNames) == "not listening";
                        // Never reached the sign-in: keep a saved password.
                        if (launchPending) { launchPending = false; WriteLaunchResult("failed noconnect " + reason + (noListener ? " nolistener" : "")); }
                        try { LogConnectFacts(lastAttempt.AddSeconds(-2)); }
                        catch (Exception ex) { Log("facts: " + ex.Message); }
                        // The folder path is shown as it is, never converted.
                        MessageBox.Show(Say(noListener ?
                            "連不上桌面分身（不是密碼的問題）。\n\n這台電腦的 Windows 沒有啟動桌面分身要用的功能。" +
                            "\n\n請依序做：" +
                            "\n1. 重新開機，再開一次桌面分身。" +
                            "\n2. 還是不行：在「開始」按鈕上按右鍵，選「終端機（系統管理員）」，輸入 sfc /scannow 按 Enter，跑完重新開機再試。" +
                            "\n3. 還是不行就是這個 Windows 少了這個功能（常見於精簡版、改過的 Windows），請改用一般模式。" +
                            "\n\n請把這個資料夾裡的 viewer.log 傳給我們：\n" :
                            "連不上桌面分身（不是密碼的問題）。\n\nWindows 的說明：" + why +
                            "\n\n請依序試：" +
                            "\n1. 關掉這個視窗和工具，重新打開工具再按一次「在桌面分身跑」。" +
                            "\n2. 重新開機後再試（剛設定完，常要重新開機才生效）。" +
                            "\n3. 用過系統優化／精簡工具，或裝過 RDP Wrapper 的電腦，Windows 的「遠端桌面服務」可能被改掉，分身會開不了。" +
                            "\n\n還是不行的話，請把這個資料夾裡的 viewer.log 傳給我們：\n") + dataDir,
                            Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        closingForReal = true;
                        form.Close();
                        return;
                    }
                    if (!microsoftRetried && IsMicrosoftAccount(account))
                    {
                        // Once: have Windows check the Microsoft account
                        // password like runas, then sign in to the clone again.
                        microsoftRetried = true;
                        microsoftCheck = RefreshMicrosoftPassword(account, password);
                        Log("Microsoft account password check (as runas): " + (microsoftCheck == 0 ? "accepted, retrying the clone once" : "error " + microsoftCheck));
                        if (microsoftCheck == 0)
                        {
                            rdpBoxText = null;
                            wantReconnect = true;
                            connect();
                            return;
                        }
                    }
                    int check = CheckSignIn(account, password);
                    // Windows checked the Microsoft account password itself: its answer counts.
                    if (microsoftCheck == 1326) check = 1326;
                    string problem = SignInProblem(check);
                    if (microsoftCheck == 0 && problem == null)
                        problem = "Windows 已經跟微軟確認這組密碼是對的，但分身還是登不進去。\n" +
                                  "請按 Win+L 鎖定畫面，選「登入選項」裡的鑰匙圖示，用微軟帳號的密碼（不是 PIN）登入電腦一次；" +
                                  "還是不行就重新開機，再開桌面分身。";
                    Log("sign-in check: " + (check == 0 ? "Windows accepts this account and password" : "error " + check));
                    if (rdpBoxText != null) why = rdpBoxText + (why.StartsWith("（") ? why : "（" + why + "）");
                    // Only a password Windows itself rejects is forgotten.
                    if (fromSaved && check != 0 && problem == null) ForgetSaved();
                    if (launchPending) { launchPending = false; WriteLaunchResult("failed 沒有登入分身"); }
                    if (problem != null || check == 0)
                    {
                        if (problem == null)
                            problem = "帳號和密碼都對，但 Windows 不讓分身用這個帳號登入。\n" +
                                      "常見於公司或學校管理的電腦（用公司或學校的帳號登入 Windows），這種電腦不能用桌面分身，請改用一般模式。";
                        Tell("登入桌面分身失敗。\n\n" + problem + "\n\nWindows 的說明：" + why + "\n帳號：" + account);
                        closingForReal = true;
                        form.Close();
                        return;
                    }
                    Tell(WrongPasswordText(account, fromSaved, why));
                    closingForReal = true;
                    form.Close();
                    return;
                }
                if (failedReconnects >= MaxReconnects)
                {
                    wantReconnect = false;
                    Log("giving up after " + failedReconnects + " reconnects");
                    tray.ShowBalloonTip(5000, Title, Say("分身連不回去了。右鍵這個圖示按「重新連線」，不行的話把這個視窗關掉再打開。"), ToolTipIcon.Warning);
                    return;
                }
                failedReconnects++;
                Log("reconnect " + failedReconnects);
                connect();
            }
            catch (Exception ex) { Log("poll failed: " + ex.Message); }
        };
        // One left from before must not end the new clone at once.
        try { File.Delete(endRequestPath); } catch { }
        timer.Start();

        // The Microsoft account password was already checked like runas
        // before this (CheckBeforeSignIn), so the player never sees Windows'
        // 「你的凭据不工作」 box (Leo 2026-11-30 「不能直接修好？」).
        connect();
        Application.Run(form);
        tray.Visible = false;
        Log("viewer exit");
        return 0;
    }
}
