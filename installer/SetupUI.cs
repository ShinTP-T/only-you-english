// Setup of the English edition: entry point, command line and the WinForms wizard. C# 5.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace OnlyYouSetup
{
    public static class Program
    {
        [DllImport("kernel32.dll")] static extern bool AttachConsole(int pid);

        static string logPath;
        static bool console;

        public static void Log(string s)
        {
            if (console) { try { Console.WriteLine(s); Console.Out.Flush(); } catch (Exception) { } }
            if (logPath != null) { try { File.AppendAllText(logPath, s + "\r\n", Encoding.UTF8); } catch (Exception) { } }
        }

        [STAThread]
        static int Main(string[] argv)
        {
            Dictionary<string, string> a = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            for (int i = 0; i < argv.Length; i++)
            {
                string k = argv[i];
                if (!k.StartsWith("/") && !k.StartsWith("-"))
                {
                    if (Array.Exists(argv, delegate(string x) { return x.Equals("/quiet", StringComparison.OrdinalIgnoreCase) || x.Equals("-quiet", StringComparison.OrdinalIgnoreCase); }))
                    { console = AttachConsole(-1); Log("ERROR unknown argument: " + k); }
                    else MessageBox.Show("Unknown argument: " + k, App.Title);
                    return 2;
                }
                k = k.Substring(1).ToLowerInvariant();
                if (k == "source" || k == "target" || k == "dir" || k == "log")
                {
                    if (i + 1 >= argv.Length) return 2;
                    a[k] = argv[++i];
                }
                else a[k] = "1";
            }
            bool quiet = a.ContainsKey("quiet");
            if (quiet) console = AttachConsole(-1);
            if (a.ContainsKey("log")) logPath = Path.GetFullPath(a["log"]);
            try
            {
                RemoveOldCopies();
                // Uninstall.exe is this program without the patch: started on its own, it uninstalls
                if (a.ContainsKey("uninstall") || Assembly.GetExecutingAssembly().GetManifestResourceInfo("patch.json") == null) return Uninstall(a, quiet);
                if (quiet) return QuietInstall(a);
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                string src, tgt;
                a.TryGetValue("source", out src);
                a.TryGetValue("target", out tgt);
                Application.Run(new SetupForm(src, tgt));
                return 0;
            }
            catch (Exception e)
            {
                string m = e is SetupError ? e.Message : "An unexpected error occurred: " + e.GetType().Name + ": " + e.Message;
                Log("ERROR " + m);
                if (!quiet) MessageBox.Show(m, App.Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
        }

        static int QuietInstall(Dictionary<string, string> a)
        {
            if (!a.ContainsKey("source") || !a.ContainsKey("target"))
            {
                Log("usage: setup /source <path> /target <path> /quiet [/desktop] [/nostartmenu] [/keepmovie] [/log <file>]");
                return 2;
            }
            a["target"] = Path.GetFullPath(a["target"]);
            PatchData p = PatchData.Load();
            Log(App.Product + " " + App.Version + " Setup");
            using (SourceSet s = SourceSet.Scan(a["source"], p, Log))
            {
                Log(s.Summary);
                foreach (string n in s.Notes) Log("NOTE " + n);
                foreach (string n in s.Problems) Log("  " + n);
                if (!s.Complete) { Log("ERROR the game files are incomplete. " + SourceSet.Expected()); return 1; }
                Options o = new Options { Desktop = a.ContainsKey("desktop"), StartMenu = !a.ContainsKey("nostartmenu"),
                                          KeepMovie = a.ContainsKey("keepmovie") };
                int last = -1;
                List<string> warn = Installer.Run(p, s, a["target"], o, Log,
                    delegate(int pc) { if (pc / 10 != last / 10) { last = pc; Log(pc + "%"); } }, delegate { return false; });
                foreach (string w in warn) Log("WARNING " + w);
                Log("OK installed to " + Path.GetFullPath(a["target"]));
                return 0;
            }
        }

        // A running program can't delete itself, so an uninstall leaves its temporary copy in %TEMP%. The next run of Setup
        // or of the uninstaller deletes it here. Only our own file names: <TempName>Uninstall-<8 hex digits>.exe
        static void RemoveOldCopies()
        {
            try
            {
                foreach (string f in Directory.GetFiles(Path.GetTempPath(), App.TempName + "Uninstall-*.exe"))
                {
                    if (!System.Text.RegularExpressions.Regex.IsMatch(Path.GetFileName(f), "Uninstall-[0-9a-f]{8}\\.exe$")) continue;
                    try { File.Delete(f); } catch (Exception) { }      // still running: next time
                }
            }
            catch (Exception) { }
        }

        // Running from inside the install folder: copy ourselves to %TEMP% and run from there, so the folder can go.
        static int Uninstall(Dictionary<string, string> a, bool quiet)
        {
            string self = Assembly.GetExecutingAssembly().Location;
            string dir;
            if (!a.TryGetValue("dir", out dir)) dir = Path.GetDirectoryName(self);
            dir = Path.GetFullPath(dir);
            if (!a.ContainsKey("cleanup") && Util.IsUnder(self, dir))
            {
                string tmp = Path.Combine(Path.GetTempPath(), App.TempName + "Uninstall-" + Guid.NewGuid().ToString("N").Substring(0, 8) + ".exe");
                File.Copy(self, tmp);
                StringBuilder args = new StringBuilder("/uninstall /cleanup /dir \"" + dir + "\"");
                if (quiet) args.Append(" /quiet");
                if (logPath != null) args.Append(" /log \"" + logPath + "\"");
                Process.Start(new ProcessStartInfo(tmp, args.ToString()) { UseShellExecute = false, WorkingDirectory = Path.GetTempPath() });
                return 0;
            }
            int rc = 0;
            try
            {
                if (!quiet)
                {
                    if (!Installer.IsOurInstall(dir))
                        throw new SetupError(dir + " is not an installation of " + App.Product + ".");
                    if (MessageBox.Show("Remove " + App.Product + " from\r\n" + dir + "?\r\n\r\nSaved games and other files created in the folder are kept.",
                                        App.Title, MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return 0;
                }
                Cursor.Current = Cursors.WaitCursor;
                string msg = Installer.Uninstall(dir, Log);
                Log("OK " + msg);
                if (!quiet) MessageBox.Show(msg, App.Title, MessageBoxButtons.OK, MessageBoxIcon.Information);
            }
            catch (Exception e)
            {
                Log("ERROR " + e.Message);
                if (!quiet) MessageBox.Show(e.Message, App.Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
                rc = 1;
            }
            return rc;
        }
    }

    // ---------------------------------------------------------------- the wizard
    public class SetupForm : Form
    {
        static readonly Color Accent = Color.FromArgb(118, 32, 46);
        static readonly Color Ok = Color.FromArgb(16, 124, 16);
        static readonly Color Bad = Color.FromArgb(196, 43, 28);

        readonly float S;
        readonly Font font, bold, titleFont, bigFont;
        readonly Panel header, body, footer;
        readonly Label title, subtitle;
        readonly Button back, next, cancel;
        readonly Panel pSource, pTarget, pProgress, pFinish;
        TextBox srcBox, tgtBox;
        Label tgtStatus, progLabel, finText;
        TextBox srcStatus, progDetail;      // read-only, scrolls and can be copied (long problem lists, errors)
        LinkLabel manual;
        ProgressBar bar;
        CheckBox desktop, playNow;
        System.Windows.Forms.Timer debounce;

        PatchData patch;
        SourceSet source;
        int scanGen;
        int page;
        volatile bool installing, cancelRequested;
        string installedTo;

        int D(int px) { return (int)Math.Round(px * S); }

        public SetupForm(string src, string tgt)
        {
            using (Graphics g = CreateGraphics()) S = g.DpiX / 96f;
            AutoScaleMode = AutoScaleMode.None;
            font = new Font("Segoe UI", 9f);
            bold = new Font("Segoe UI Semibold", 9f);
            titleFont = new Font("Segoe UI Semibold", 14f);
            bigFont = new Font("Segoe UI Semibold", 11f);
            Font = font;
            Text = App.Title;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(D(620), D(440));
            BackColor = Color.White;
            try { Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location); } catch (Exception) { }

            header = new Panel { Dock = DockStyle.Top, Height = D(72), BackColor = Accent };
            title = new Label { Text = App.Product, Font = titleFont, ForeColor = Color.White, AutoSize = true,
                                Location = new Point(D(24), D(12)), BackColor = Color.Transparent };
            subtitle = new Label { Text = "", ForeColor = Color.FromArgb(246, 226, 226), AutoSize = true,
                                   Location = new Point(D(26), D(44)), BackColor = Color.Transparent };
            header.Controls.Add(title);
            header.Controls.Add(subtitle);

            footer = new Panel { Dock = DockStyle.Bottom, Height = D(56), BackColor = Color.FromArgb(243, 243, 243) };
            footer.Paint += delegate(object o, PaintEventArgs e) { e.Graphics.DrawLine(new Pen(Color.FromArgb(220, 220, 220)), 0, 0, footer.Width, 0); };
            cancel = Btn("Cancel", D(620 - 24 - 96));
            next = Btn("Next >", D(620 - 24 - 96 - 12 - 96));
            back = Btn("< Back", D(620 - 24 - 96 - 12 - 96 - 4 - 96));
            footer.Controls.AddRange(new Control[] { back, next, cancel });
            back.Click += delegate
            {
                if (page == 1) Show(0);
                else if (page == 2 && !installing) { SetStatus(progDetail, "", SystemColors.ControlText); bar.Value = 0; Show(1); }
            };
            next.Click += delegate { Next(); };
            cancel.Click += delegate { Close(); };
            AcceptButton = next;

            body = new Panel { Location = new Point(0, D(72)), Size = new Size(D(620), D(440 - 72 - 56)), BackColor = Color.White };
            Controls.Add(body);
            Controls.Add(header);
            Controls.Add(footer);

            pSource = BuildSource();
            pTarget = BuildTarget();
            pProgress = BuildProgress();
            pFinish = BuildFinish();
            foreach (Panel p in new Panel[] { pSource, pTarget, pProgress, pFinish }) { p.Visible = false; body.Controls.Add(p); }

            try { patch = PatchData.Load(); }
            catch (Exception e) { MessageBox.Show(e.Message, App.Title, MessageBoxButtons.OK, MessageBoxIcon.Error); }

            string prev = null;
            try { prev = Installer.PreviousInstall(); } catch (Exception) { }
            tgtBox.Text = !string.IsNullOrEmpty(tgt) ? tgt : prev ?? App.DefaultTarget;
            Show(0);
            if (!string.IsNullOrEmpty(src)) srcBox.Text = src;
            else
            {
                SetStatus(srcStatus, "Searching for a copy of the game ...", SystemColors.GrayText);
                Thread t = new Thread(delegate()
                {
                    string found = null;
                    try { found = SourceSet.AutoDetect(); } catch (Exception) { }
                    Ui(delegate
                    {
                        if (srcBox.Text.Length > 0) return;
                        if (found != null) srcBox.Text = found;
                        else SetStatus(srcStatus, "No copy of the game was found automatically. Choose Folder... for the disc, an installed copy or an " +
                                                  "extracted archive, or File... for a disc image (.iso, .img, .bin or .mdf).", SystemColors.ControlText);
                    });
                }) { IsBackground = true };
                t.Start();
            }
            FormClosing += OnClosing;
        }

        Button Btn(string text, int x)
        {
            return new Button { Text = text, Size = new Size(D(96), D(28)), Location = new Point(x, D(14)), FlatStyle = FlatStyle.System };
        }

        Panel Page()
        {
            return new Panel { Location = new Point(D(28), D(20)), Size = new Size(D(620 - 56), D(440 - 72 - 56 - 28)) };
        }

        Label Text_(Panel p, string text, int y, int h, Font f)
        {
            Label l = new Label { Text = text, Location = new Point(0, D(y)), Size = new Size(p.Width, D(h)), Font = f ?? font };
            p.Controls.Add(l);
            return l;
        }

        // A read-only, borderless text box that looks like a label but scrolls and lets the player copy the text.
        TextBox Note(Panel p, int y, int h)
        {
            TextBox t = new TextBox { Location = new Point(0, D(y)), Size = new Size(p.Width, D(h)), Multiline = true, ReadOnly = true,
                                      BorderStyle = BorderStyle.None, BackColor = Color.White, ScrollBars = ScrollBars.None,
                                      TabStop = false, WordWrap = true };
            t.TextChanged += delegate
            {
                Size need = TextRenderer.MeasureText(t.Text + "\r\n", t.Font, new Size(t.ClientSize.Width - D(20), int.MaxValue),
                                                     TextFormatFlags.WordBreak | TextFormatFlags.TextBoxControl);
                t.ScrollBars = need.Height > t.ClientSize.Height ? ScrollBars.Vertical : ScrollBars.None;
            };
            p.Controls.Add(t);
            return t;
        }

        Panel BuildSource()
        {
            Panel p = Page();
            Text_(p, "This program installs the English edition of " + App.Name + ", a nightclub simulation by PSD (2000).\r\n\r\n" +
                     "A copy of the Taiwanese release is required: the disc, a disc image (.iso, .img, .bin or .mdf) or an installed " +
                     "copy. Archives (.rar, .zip or .7z) must be extracted beforehand. The copy is verified and is never changed.", 0, 84, null);
            Text_(p, "Copy of the game", 92, 20, bold);
            srcBox = new TextBox { Location = new Point(0, D(116)), Width = p.Width - D(2 * 92 + 16) };
            Button bf = new Button { Text = "Folder...", Location = new Point(p.Width - D(2 * 92 + 8), D(114)), Size = new Size(D(92), D(26)), FlatStyle = FlatStyle.System };
            Button bx = new Button { Text = "File...", Location = new Point(p.Width - D(92), D(114)), Size = new Size(D(92), D(26)), FlatStyle = FlatStyle.System };
            p.Controls.AddRange(new Control[] { srcBox, bf, bx });
            srcStatus = Note(p, 150, 130);
            debounce = new System.Windows.Forms.Timer { Interval = 500 };
            debounce.Tick += delegate { debounce.Stop(); StartScan(); };
            srcBox.TextChanged += delegate { next.Enabled = false; debounce.Stop(); debounce.Start(); };
            bf.Click += delegate
            {
                using (FolderBrowserDialog d = new FolderBrowserDialog { Description = "Select the folder that contains " + App.ShortName + " (the disc drive, the game folder or an extracted archive).", ShowNewFolderButton = false })
                {
                    if (Directory.Exists(srcBox.Text)) d.SelectedPath = srcBox.Text;
                    if (d.ShowDialog(this) == DialogResult.OK) srcBox.Text = d.SelectedPath;
                }
            };
            bx.Click += delegate
            {
                using (OpenFileDialog d = new OpenFileDialog { Title = "Select a disc image or " + App.GameExe, Filter = "Disc images and " + App.GameExe + "|*.iso;*.img;*.bin;*.mdf;" + App.GameExe + "|All files (*.*)|*.*" })
                    if (d.ShowDialog(this) == DialogResult.OK) srcBox.Text = d.FileName;
            };
            return p;
        }

        Panel BuildTarget()
        {
            Panel p = Page();
            Text_(p, "Installation folder", 0, 20, bold);
            tgtBox = new TextBox { Location = new Point(0, D(26)), Width = p.Width - D(100) };
            Button b = new Button { Text = "Browse...", Location = new Point(p.Width - D(92), D(24)), Size = new Size(D(92), D(26)), FlatStyle = FlatStyle.System };
            p.Controls.AddRange(new Control[] { tgtBox, b });
            Text_(p, "The game is installed in a new folder (about " + App.GameMB + " MB; about " + App.NeedMB + " MB of free space are required during installation). The original copy remains unchanged. " +
                     "Shortcuts to the game and its manual are added to the Start menu. The game can be removed in Windows Settings > Apps.", 60, 48, null);
            desktop = new CheckBox { Text = "Create a desktop shortcut", Checked = true, Location = new Point(0, D(114)), AutoSize = true, FlatStyle = FlatStyle.Standard };
            p.Controls.Add(desktop);
            tgtStatus = Text_(p, "", 150, 90, null);
            tgtBox.TextChanged += delegate { ValidateTarget(); };
            b.Click += delegate
            {
                using (FolderBrowserDialog d = new FolderBrowserDialog { Description = "Select the installation folder for " + App.Product + ". If the selected folder is not empty, the folder \"" + App.DefaultFolderName + "\" is added." })
                {
                    if (d.ShowDialog(this) == DialogResult.OK)
                    {
                        string t = d.SelectedPath;
                        try { if (!Installer.IsMissingOrEmpty(t) && !Installer.IsOurInstall(t)) t = Path.Combine(t, App.DefaultFolderName); }
                        catch (Exception) { }     // ValidateTarget explains it
                        tgtBox.Text = t;
                    }
                }
            };
            return p;
        }

        Panel BuildProgress()
        {
            Panel p = Page();
            progLabel = Text_(p, "Installing ...", 20, 24, bigFont);
            bar = new ProgressBar { Location = new Point(0, D(56)), Size = new Size(p.Width, D(22)), Minimum = 0, Maximum = 100 };
            p.Controls.Add(bar);
            progDetail = Note(p, 92, 170);
            return p;
        }

        Panel BuildFinish()
        {
            Panel p = Page();
            Text_(p, App.Product + " has been installed.", 8, 28, bigFont);
            finText = Text_(p, "", 44, 156, null);
            manual = new LinkLabel { Text = "Open the player's manual (" + App.Manual + ")", Location = new Point(0, D(206)), AutoSize = true,
                                     LinkColor = Accent, ActiveLinkColor = Accent };
            manual.LinkClicked += delegate
            {
                try { Process.Start(new ProcessStartInfo(Path.Combine(installedTo, App.Manual)) { UseShellExecute = true }); }
                catch (Exception e) { MessageBox.Show("The file could not be opened: " + App.Manual + ": " + e.Message, App.Title); }
            };
            playNow = new CheckBox { Text = "Start the game", Checked = true, Location = new Point(0, D(252)), AutoSize = true, FlatStyle = FlatStyle.Standard };
            p.Controls.AddRange(new Control[] { manual, playNow });
            return p;
        }

        void Show(int n)
        {
            page = n;
            pSource.Visible = n == 0; pTarget.Visible = n == 1; pProgress.Visible = n == 2; pFinish.Visible = n == 3;
            back.Visible = n == 1;
            back.Enabled = true;
            cancel.Visible = n != 3;
            next.Text = n == 1 ? "Install" : n == 3 ? "Finish" : "Next >";
            subtitle.Text = n == 0 ? "Installation of the unofficial English translation"
                          : n == 1 ? "Selection of the installation folder"
                          : n == 2 ? "Installation in progress" : "Installation complete";
            if (n == 0) next.Enabled = source != null && source.Complete;
            if (n == 1) ValidateTarget();
            if (n == 2) next.Enabled = false;
            if (n == 3) next.Enabled = true;
        }

        void Next()
        {
            if (page == 0 && source != null && source.Complete) Show(1);
            else if (page == 1) Install();
            else if (page == 3)
            {
                if (playNow.Checked && installedTo != null)
                {
                    try { Process.Start(new ProcessStartInfo(Path.Combine(installedTo, App.GameExe)) { WorkingDirectory = installedTo, UseShellExecute = true }); }
                    catch (Exception e) { MessageBox.Show("The game could not be started: " + e.Message, App.Title); }
                }
                Close();
            }
        }

        void Ui(MethodInvoker m)
        {
            if (IsDisposed || Disposing) return;
            if (!IsHandleCreated) { m(); return; }
            try { BeginInvoke(m); } catch (InvalidOperationException) { }     // the window closed meanwhile
        }

        bool updating;     // installing over an existing install

        static void SetStatus(Control l, string text, Color c) { l.Text = text; l.ForeColor = c; }

        void StartScan()
        {
            int gen = ++scanGen;
            string path = srcBox.Text.Trim().Trim('"');
            if (source != null) { source.Dispose(); source = null; }
            next.Enabled = false;
            if (path.Length == 0 || patch == null) return;
            SetStatus(srcStatus, "Checking " + path + " ...", SystemColors.GrayText);
            Thread t = new Thread(delegate()
            {
                SourceSet s = null;
                string err = null;
                try
                {
                    s = SourceSet.Scan(path, patch, delegate(string m) { Ui(delegate { if (gen == scanGen) SetStatus(srcStatus, m, SystemColors.GrayText); }); });
                }
                catch (Exception e) { err = e is SetupError ? e.Message : "The following could not be read: " + path + ": " + e.Message; }
                Ui(delegate
                {
                    if (gen != scanGen) { if (s != null) s.Dispose(); return; }
                    if (err != null) { SetStatus(srcStatus, err, Bad); return; }
                    source = s;
                    StringBuilder sb = new StringBuilder();
                    sb.Append(s.Complete ? "" : "This copy cannot be used. ").Append(s.Summary);
                    foreach (string n in s.Notes) sb.Append("\r\n").Append(n);
                    foreach (string pr in s.Problems) sb.Append("\r\n  ").Append(pr);
                    if (!s.Complete) sb.Append("\r\n").Append(SourceSet.Expected());
                    SetStatus(srcStatus, sb.ToString(), s.Complete ? Ok : Bad);
                    if (page == 0) next.Enabled = s.Complete;
                });
            }) { IsBackground = true };
            t.Start();
        }

        bool ValidateTarget()
        {
            string err = Installer.CheckTarget(tgtBox.Text, source);
            if (err == null)
            {
                string full = Path.GetFullPath(tgtBox.Text.Trim());
                SetStatus(tgtStatus, Installer.IsOurInstall(full) ? "The English edition is already installed in this folder and will be updated. Saved games are kept." : "", Ok);
            }
            else SetStatus(tgtStatus, err, Bad);
            if (page == 1) next.Enabled = err == null;
            return err == null;
        }

        void Install()
        {
            if (!ValidateTarget() || source == null || !source.Complete) return;
            string target = Path.GetFullPath(tgtBox.Text.Trim()).TrimEnd('\\');
            Options o = new Options { Desktop = desktop.Checked, StartMenu = true };
            bool update = updating = Installer.IsOurInstall(target);
            Show(2);
            back.Visible = false;
            installing = true;
            cancelRequested = false;
            Thread t = new Thread(delegate()
            {
                string err = null;
                List<string> warn = null;
                try
                {
                    warn = Installer.Run(patch, source, target, o,
                        delegate(string m) { Ui(delegate { progLabel.Text = m; }); },
                        delegate(int pc) { Ui(delegate { bar.Value = Math.Max(0, Math.Min(100, pc)); }); },
                        delegate { return cancelRequested; });
                }
                catch (Exception e)
                {
                    err = e is SetupError ? e.Message
                        : (e is IOException || e is UnauthorizedAccessException) ? "A file could not be written: " + e.Message
                        : "An unexpected error occurred (" + e.GetType().Name + ": " + e.Message + ").";
                }
                Ui(delegate
                {
                    installing = false;
                    if (err != null)
                    {
                        progLabel.Text = cancelRequested ? "The installation was cancelled." : "The installation could not be completed.";
                        SetStatus(progDetail, err + "\r\n\r\n" + (update
                            ? "The English edition in " + target + " may be incomplete. Running Setup again repairs it. Saved games were not changed."
                            : "No files were left in " + target + ".") + " Choose Back to try again.", Bad);
                        back.Visible = true;
                        back.Enabled = true;
                        return;
                    }
                    installedTo = target;
                    StringBuilder sb = new StringBuilder();
                    sb.Append("Installation folder: ").Append(target).Append(".\r\n\r\n");
                    sb.Append("The game is started from the Start menu with " + App.ShortName + " (English).\r\n");
                    sb.Append("It opens in full screen, or in the mode last used. Alt+Enter or F11 switches between full screen and a window; Esc also leaves full screen.\r\n");
                    sb.Append("The game must remain in this folder. If the folder is moved, Setup must be run again.\r\n");
                    sb.Append("The game can be removed in Windows Settings > Apps > Installed apps.");
                    if (cancelRequested) sb.Append("\r\n\r\nNote: The installation had already been completed when cancellation was requested.");
                    if (warn != null) foreach (string w in warn) sb.Append("\r\n\r\nNote: ").Append(w);
                    finText.Text = sb.ToString();
                    manual.Visible = File.Exists(Path.Combine(target, App.Manual));
                    Show(3);
                });
            }) { IsBackground = true };
            t.Start();
        }

        void OnClosing(object o, FormClosingEventArgs e)
        {
            if (installing)
            {
                if (MessageBox.Show("Cancel the installation? " + (updating
                                        ? "The installed game will be incomplete until Setup is run again. Saved games are kept."
                                        : "The files written so far will be removed."), App.Title,
                                    MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes)
                {
                    if (installing) cancelRequested = true;
                    else if (page == 3) MessageBox.Show("The installation had already been completed. The game can be removed in Windows Settings > Apps > Installed apps.", App.Title);
                }
                e.Cancel = true;
                return;
            }
            if (source != null) source.Dispose();
        }
    }
}
