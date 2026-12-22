// Setup of the English edition (names and constants: tools/oy/game.py, class App).
// One self-contained EXE: reads the player's own copy of the Taiwanese release (the disc, a disc image, or an installed
// folder), checks every file against the patch's base list, writes the English build into a NEW folder, converts the
// movies, and registers shortcuts, the game's registry values and an uninstaller (all per user).
// C# 5 (the .NET Framework 4.x csc.exe): no newer syntax.
//
// Command line (testing / scripting):
//   setup.exe /source <path> /target <path> /quiet [/desktop] [/nostartmenu] [/keepmovie] [/log <file>]
//   setup.exe /uninstall [/dir <install folder>] [/quiet] [/log <file>]
// Exit codes: 0 ok, 1 failed, 2 bad arguments.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

namespace OnlyYouSetup
{
    public class SetupError : Exception { public SetupError(string m) : base(m) { } }
    public class CancelError : SetupError { public CancelError() : base("The installation was cancelled.") { } }
    public class MovieInfo { public string Path; public int Frames; }

    public static partial class App
    {
        // Default install folder: %LOCALAPPDATA%\Programs\<DefaultFolderName>.
        public static string DefaultTarget
        {
            get
            {
                return Path.Combine(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                                 "Programs"), DefaultFolderName);
            }
        }
    }

    // ---------------------------------------------------------------- utilities
    public static class Util
    {
        public static string Hex(byte[] b)
        {
            StringBuilder sb = new StringBuilder(b.Length * 2);
            foreach (byte x in b) sb.Append(x.ToString("x2"));
            return sb.ToString();
        }

        public static byte[] FromHex(string s)
        {
            byte[] b = new byte[s.Length / 2];
            for (int i = 0; i < b.Length; i++) b[i] = (byte)(Nib(s[2 * i]) << 4 | Nib(s[2 * i + 1]));
            return b;
        }

        static int Nib(char c) { return c <= '9' ? c - '0' : (c | 0x20) - 'a' + 10; }

        public static string Sha(byte[] b)
        {
            HashAlgorithm h;
            try { h = new SHA256Cng(); } catch (Exception) { h = SHA256.Create(); }
            using (h) return Hex(h.ComputeHash(b));
        }

        public static string N(long n) { return n.ToString("#,0"); }

        public static string Local(string rel) { return rel.Replace('/', '\\'); }

        public static byte[] ReadAll(Stream s)
        {
            using (MemoryStream m = new MemoryStream()) { s.CopyTo(m); return m.ToArray(); }
        }

        public static bool IsUnder(string path, string dir)
        {
            string p = Path.GetFullPath(path).TrimEnd('\\') + "\\", d = Path.GetFullPath(dir).TrimEnd('\\') + "\\";
            return p.StartsWith(d, StringComparison.OrdinalIgnoreCase);
        }
    }

    // ---------------------------------------------------------------- the patch (App.PatchFormat)
    public class FileOp
    {
        public string Name, OrigSha, NewSha;
        public int Size;
        public int[][] Copies;
        public List<KeyValuePair<int, byte[]>> Runs;

        public static FileOp From(Dictionary<string, object> d, FileOp f)
        {
            f.Name = (string)d["name"];
            f.OrigSha = d.ContainsKey("orig_sha256") ? d["orig_sha256"] as string : null;
            f.NewSha = (string)d["new_sha256"];
            f.Size = Convert.ToInt32(d["size"]);
            object[] cp = (object[])d["copies"];
            f.Copies = new int[cp.Length][];
            for (int i = 0; i < cp.Length; i++)
            {
                object[] c = (object[])cp[i];
                f.Copies[i] = new int[] { Convert.ToInt32(c[0]), Convert.ToInt32(c[1]), Convert.ToInt32(c[2]) };
            }
            f.Runs = new List<KeyValuePair<int, byte[]>>();
            foreach (object o in (object[])d["runs"])
            {
                object[] r = (object[])o;
                f.Runs.Add(new KeyValuePair<int, byte[]>(Convert.ToInt32(r[0]), Util.FromHex((string)r[1])));
            }
            return f;
        }

        public byte[] Rebuild(byte[] data)
        {
            byte[] buf = new byte[Size];
            foreach (int[] c in Copies) Buffer.BlockCopy(data, c[1], buf, c[0], c[2]);
            foreach (KeyValuePair<int, byte[]> r in Runs) Buffer.BlockCopy(r.Value, 0, buf, r.Key, r.Value.Length);
            return buf;
        }
    }

    public class BaseFile
    {
        public string Path, Sha;
        public long Size;
    }

    public class PatchData
    {
        public string Label;
        public List<BaseFile> Base = new List<BaseFile>();
        public Dictionary<string, FileOp> Files = new Dictionary<string, FileOp>(StringComparer.OrdinalIgnoreCase);
        public long TotalSize;

        public static PatchData Load()
        {
            Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("patch.json");   // plain text on purpose: anyone can inspect it
            if (s == null) throw new SetupError("this Setup has no patch inside (build it with tools/oy/release.py)");
            string json;
            using (s) json = Encoding.UTF8.GetString(Util.ReadAll(s));
            JavaScriptSerializer js = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
            Dictionary<string, object> d = (Dictionary<string, object>)js.DeserializeObject(json);
            if ((string)d["format"] != App.PatchFormat) throw new SetupError("unknown patch format");
            PatchData p = new PatchData();
            p.Label = d["label"] as string;
            foreach (object o in (object[])d["base"])
            {
                object[] r = (object[])o;
                BaseFile b = new BaseFile { Path = (string)r[0], Size = Convert.ToInt64(r[1]), Sha = (string)r[2] };
                p.Base.Add(b);
            }
            foreach (object o in (object[])d["files"])
            {
                FileOp f = FileOp.From((Dictionary<string, object>)o, new FileOp());
                p.Files[f.Name] = f;
            }
            foreach (BaseFile b in p.Base)
            {
                FileOp f;
                p.TotalSize += p.Files.TryGetValue(b.Path, out f) ? f.Size : b.Size;
            }
            foreach (FileOp f in p.Files.Values) if (f.OrigSha == null) p.TotalSize += f.Size;
            return p;
        }

        public BaseFile Find(string path)
        {
            foreach (BaseFile b in Base) if (string.Equals(b.Path, path, StringComparison.OrdinalIgnoreCase)) return b;
            return null;
        }
    }

    // ---------------------------------------------------------------- the player's copy
    public abstract class Item
    {
        public string Where;          // for messages
        public long Size;
        public abstract byte[] Read();
    }

    public class DiskItem : Item
    {
        public string FilePath;
        public override byte[] Read() { return File.ReadAllBytes(FilePath); }
    }

    public class ImageItem : Item
    {
        public DiscImage Image;
        public DiscEntry Entry;
        public override byte[] Read()
        {
            byte[] b = Image.Read(Entry.Sector, Entry.Size);
            if (b == null) throw new SetupError("The following could not be read: " + Where + ".");
            return b;
        }
    }

    // data1.cab / data2.cab, read once when the first file in it is needed.
    public class CabVolume
    {
        public string Where;
        public Func<byte[]> Load;
        byte[] data;
        public byte[] Data { get { lock (this) { if (data == null) data = Load(); return data; } } }
    }

    public class CabItem : Item
    {
        public CabVolume Volume;
        public CabEntry Entry;
        public override byte[] Read()
        {
            byte[] b = Is6Cab.Expand(Entry, Volume.Data);
            if (b == null) throw new SetupError("The following could not be read: " + Where + ".");
            return b;
        }
    }

    // Finds and checks every base file in whatever the player pointed at: a folder (searched recursively), a disc image, or
    // the game's program in an installed copy. On the disc almost everything is packed in InstallShield cabinets, which are
    // read directly. Files are recognised by size + SHA-256 alone, so it doesn't matter what they are called (three of the
    // originals have Chinese names, which come out differently on every PC).
    public class SourceSet : IDisposable
    {
        public Dictionary<string, Item> Found = new Dictionary<string, Item>(StringComparer.OrdinalIgnoreCase);
        public List<string> Problems = new List<string>();
        public List<string> Notes = new List<string>();
        public List<string> Roots = new List<string>();      // folders we read from (never written to)
        public bool Complete;
        public string Summary;
        readonly List<DiscImage> images = new List<DiscImage>();

        public void Dispose() { foreach (DiscImage i in images) i.Dispose(); images.Clear(); }

        static bool HasExt(string path, params string[] exts)
        {
            return Array.IndexOf(exts, Path.GetExtension(path).ToLowerInvariant()) >= 0;
        }

        static bool IsImageName(string path) { return HasExt(path, ".img", ".bin", ".iso", ".mdf"); }
        static bool IsArchiveName(string path) { return HasExt(path, ".rar", ".zip", ".7z"); }

        static IEnumerable<string> Walk(string dir, int depth)
        {
            string[] files, dirs;
            try { files = Directory.GetFiles(dir); dirs = Directory.GetDirectories(dir); }
            catch (Exception) { yield break; }
            foreach (string f in files) yield return f;
            if (depth <= 0) yield break;
            foreach (string d in dirs)
            {
                try { if ((File.GetAttributes(d) & FileAttributes.ReparsePoint) != 0) continue; }
                catch (Exception) { continue; }
                foreach (string f in Walk(d, depth - 1)) yield return f;
            }
        }

        public static SourceSet Scan(string input, PatchData patch, Action<string> status)
        {
            SourceSet s = new SourceSet();
            try { s.DoScan(input, patch, status); }
            catch (Exception) { s.Dispose(); throw; }
            return s;
        }

        static bool IsCabHeader(string name) { return name.Equals("data1.hdr", StringComparison.OrdinalIgnoreCase); }

        // On the disc the program is in \Program and everything else in the cabinets one level up.
        static string DiscFolder(string dir)
        {
            string up = Path.GetDirectoryName(dir);
            return up != null && File.Exists(Path.Combine(up, "data1.hdr")) ? up : dir;
        }

        // The packed files of one disc. volume: name -> how to read that file, or null if it isn't there.
        void AddCabinet(byte[] header, string where, Func<string, Func<byte[]>> volume, HashSet<long> sizes, List<Item> cands)
        {
            Is6Cab cab = Is6Cab.Open(header);
            if (cab == null) { Notes.Add(where + " is damaged or not from this game."); return; }
            Dictionary<int, CabVolume> vols = new Dictionary<int, CabVolume>();
            foreach (CabEntry e in cab.Files)
            {
                if (!sizes.Contains(e.Size)) continue;
                CabVolume v;
                if (!vols.TryGetValue(e.Volume, out v))
                {
                    string n = "data" + e.Volume + ".cab";
                    Func<byte[]> load = volume(n);
                    vols[e.Volume] = v = load == null ? null : new CabVolume { Where = where.Substring(0, where.Length - 9) + n, Load = load };
                    if (load == null) Notes.Add(n + " is missing next to " + where + ".");
                }
                if (v != null) cands.Add(new CabItem { Volume = v, Entry = e, Size = e.Size, Where = v.Where + " > " + e.Path });
            }
        }

        void AddImageCabinets(DiscImage d, string image, HashSet<long> sizes, List<Item> cands)
        {
            foreach (DiscEntry h in d.Files)
            {
                if (!IsCabHeader(Path.GetFileName(h.Path)) || h.Size > 16 << 20) continue;
                string folder = h.Path.Substring(0, h.Path.Length - 9);
                byte[] header = d.Read(h.Sector, h.Size);
                AddCabinet(header, image + " > " + h.Path, delegate(string n)
                {
                    DiscEntry v = d.Files.Find(delegate(DiscEntry x) { return x.Path.Equals(folder + n, StringComparison.OrdinalIgnoreCase); });
                    return v == null ? (Func<byte[]>)null : delegate { return d.Read(v.Sector, v.Size); };
                }, sizes, cands);
            }
        }

        void AddFolderCabinets(string headerFile, HashSet<long> sizes, List<Item> cands)
        {
            byte[] header;
            try { header = File.ReadAllBytes(headerFile); } catch (Exception) { return; }
            AddCabinet(header, headerFile, delegate(string n)
            {
                string f = Path.Combine(Path.GetDirectoryName(headerFile), n);
                return File.Exists(f) ? delegate { return File.ReadAllBytes(f); } : (Func<byte[]>)null;
            }, sizes, cands);
        }

        // The files to look at for what the player chose.
        List<string> Candidates(string input)
        {
            List<string> files = new List<string>();
            if (File.Exists(input))
            {
                string name = Path.GetFileName(input), dir = Path.GetDirectoryName(input);
                if (IsArchiveName(input))
                    throw new SetupError(name + " is an archive. It must first be extracted (for example with 7-Zip), " +
                                         "and the disc image or the extracted folder then selected.");
                if (IsImageName(input)) { files.Add(input); Roots.Add(input); }
                else if (HasExt(input, ".ccd", ".cue", ".sub", ".mds"))
                {
                    foreach (string f in Walk(dir, 0))
                        if (Path.GetFileNameWithoutExtension(f).Equals(Path.GetFileNameWithoutExtension(input), StringComparison.OrdinalIgnoreCase))
                            files.Add(f);
                    Roots.Add(input);
                }
                else if (name.Equals(App.GameExe, StringComparison.OrdinalIgnoreCase) || IsCabHeader(name))
                {
                    dir = DiscFolder(dir);
                    files.AddRange(Walk(dir, 8));
                    Roots.Add(dir);
                }
                else throw new SetupError(name + " is not a disc image or the game's program.\r\n" + Expected());
            }
            else if (Directory.Exists(input)) { files.AddRange(Walk(input, 8)); Roots.Add(input); }
            else throw new SetupError("Not found: " + input);
            return files;
        }

        void DoScan(string input, PatchData patch, Action<string> status)
        {
            input = Path.GetFullPath(input.Trim().Trim('"'));
            List<string> files = Candidates(input);

            HashSet<long> sizes = new HashSet<long>();
            foreach (BaseFile b in patch.Base) sizes.Add(b.Size);
            List<Item> cands = new List<Item>();
            HashSet<string> seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (string f in files)
            {
                if (!seen.Add(f)) continue;
                long len;
                try { len = new FileInfo(f).Length; } catch (Exception) { continue; }
                if (IsImageName(f) && len > App.MinImageSize)
                {
                    status("Reading " + Path.GetFileName(f) + " ...");
                    DiscImage d = DiscImage.Open(f);
                    if (d == null) { Notes.Add(Path.GetFileName(f) + " is not a disc image Setup can read."); continue; }
                    images.Add(d);
                    foreach (DiscEntry e in d.Files)
                        if (sizes.Contains(e.Size))
                            cands.Add(new ImageItem { Image = d, Entry = e, Size = e.Size, Where = Path.GetFileName(f) + " > " + e.Path });
                    AddImageCabinets(d, Path.GetFileName(f), sizes, cands);
                }
                else
                {
                    if (sizes.Contains(len)) cands.Add(new DiskItem { FilePath = f, Size = len, Where = f });
                    if (IsCabHeader(Path.GetFileName(f)) && len <= 16 << 20) AddFolderCabinets(f, sizes, cands);
                }
            }

            Dictionary<string, Item> bySha = new Dictionary<string, Item>();
            int done = 0;
            List<string> unreadable = new List<string>();      // a scratched CD or a locked file: another copy may be fine
            foreach (Item it in cands)
            {
                if (done++ % 100 == 0) status("Checking the game files ... " + (done * 100L / cands.Count) + "%");
                string h;
                try { h = Util.Sha(it.Read()); } catch (Exception) { unreadable.Add(it.Where); continue; }
                if (!bySha.ContainsKey(h)) bySha[h] = it;
            }
            List<BaseFile> missing = new List<BaseFile>();
            foreach (BaseFile b in patch.Base)
            {
                Item it;
                if (bySha.TryGetValue(b.Sha, out it)) Found[b.Path] = it;
                else missing.Add(b);
            }
            Complete = missing.Count == 0;
            if (Complete)
            {
                Summary = "All " + Util.N(patch.Base.Count) + " game files found and verified.";
                Notes.Clear();
                return;
            }
            if (Found.Count < patch.Base.Count / 10)
            {
                string arch = files.Find(IsArchiveName);
                throw new SetupError(App.ShortName + " was not found in " + input + "." +
                                     (arch != null ? " There is an archive here (" + Path.GetFileName(arch) + "), which must first be extracted." : "") +
                                     "\r\n" + Expected());
            }
            Summary = Util.N(missing.Count) + " of " + Util.N(patch.Base.Count) + " game files are missing or changed" +
                      (missing.Count > 8 ? " (first 8 listed)" : "") + ".";
            for (int i = 0; i < missing.Count && i < 8; i++) Problems.Add(Util.Local(missing[i].Path));
            if (unreadable.Count > 0) Notes.Add(Util.N(unreadable.Count) + (unreadable.Count == 1 ? " file" : " files") + " could not be read, for example " + unreadable[0] + ".");
            if (File.Exists(Path.Combine(Roots[0], App.RecordFile)))
                Notes.Add("The English edition appears to be installed in this folder. The original copy of the game is required instead.");
        }

        public static string Expected()
        {
            return "Expected: the Taiwanese release of " + App.ShortName + " (2000): its disc, a disc image (.iso, .img, .bin or .mdf), or an " +
                   "installed copy.";
        }

        // An original game program: in an installed copy, or on the disc in \Program.
        static bool IsOriginalExe(string f, long len)
        {
            if (len != App.GameExeSize || !Path.GetFileName(f).Equals(App.GameExe, StringComparison.OrdinalIgnoreCase)) return false;
            try { return Util.Sha(File.ReadAllBytes(f)) == App.GameExeSha; } catch (Exception) { return false; }
        }

        // Look for a copy: CD drives, next to Setup, Downloads, Desktop, Documents. Returns a path or null.
        public static string AutoDetect()
        {
            try
            {
                foreach (DriveInfo di in DriveInfo.GetDrives())
                    if (di.DriveType == DriveType.CDRom && di.IsReady && File.Exists(Path.Combine(di.RootDirectory.FullName, @"Program\" + App.GameExe)))
                        return di.RootDirectory.FullName;
            }
            catch (Exception) { }
            List<string> roots = new List<string>();
            try { roots.Add(Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location)); } catch (Exception) { }
            string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            roots.Add(Path.Combine(home, "Downloads"));
            roots.Add(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory));
            roots.Add(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments));
            Stopwatch sw = Stopwatch.StartNew();
            foreach (string r in roots)
            {
                if (string.IsNullOrEmpty(r) || !Directory.Exists(r)) continue;
                foreach (string f in Walk(r, 3))
                {
                    if (sw.ElapsedMilliseconds > 8000) return null;
                    long len;
                    try { len = new FileInfo(f).Length; } catch (Exception) { continue; }
                    if (IsOriginalExe(f, len)) return DiscFolder(Path.GetDirectoryName(f));
                    if (len <= App.MinImageSize || !IsImageName(f)) continue;
                    using (DiscImage d = DiscImage.Open(f))
                        if (d != null && d.Files.Exists(delegate(DiscEntry e)
                            { return e.Size == App.GameExeSize && Path.GetFileName(e.Path).Equals(App.GameExe, StringComparison.OrdinalIgnoreCase); }))
                            return f;
                }
            }
            return null;
        }
    }

    // ---------------------------------------------------------------- install / uninstall
    public class Options
    {
        public bool StartMenu = true, Desktop = true, KeepMovie;
    }

    public static class Installer
    {
        public static string CheckTarget(string target, SourceSet src)
        {
            string hint = " Another folder must be selected, for example " + App.SuggestedTarget + ".";
            if (string.IsNullOrWhiteSpace(target)) return "An installation folder must be selected.";
            string full;
            try
            {
                target = target.Trim();
                full = Path.GetFullPath(target).TrimEnd('\\');
                if (!Path.IsPathRooted(target) || full.StartsWith(@"\\")) return "The folder must be on a local drive, for example " + App.SuggestedTarget + ".";
            }
            catch (Exception) { return "This is not a valid folder path." + hint; }
            Encoding ansi = Encoding.Default;
            byte[] ab = ansi.GetBytes(full);
            if (ansi.GetString(ab) != full)
                return "This folder path contains characters that the game cannot read on this PC, for example in the Windows user name." + hint;
            if (ab.Length > App.MaxTargetLength)
                return "This folder path is too long for the game (" + ab.Length + " characters; at most " +
                       App.MaxTargetLength + ")." + hint;
            if (full.Length <= 3) return "The game cannot be installed in the root of a drive." + hint;
            if (src != null)
                foreach (string r in src.Roots)
                {
                    if (!Directory.Exists(r))
                    {
                        // a disc image: only the file itself must stay apart (it may sit in Downloads next to the target)
                        if (Util.IsUnder(r, full) || string.Equals(r, full, StringComparison.OrdinalIgnoreCase))
                            return "The installation folder must not contain the disc image (" + r + ").";
                        continue;
                    }
                    string rd = r;
                    if (Util.IsUnder(full, rd) || Util.IsUnder(rd, full))
                        return "The installation folder must be outside the original copy of the game (" + rd + ").";
                }
            if (File.Exists(full)) return "A file with this name already exists." + hint;
            bool empty;
            try { empty = IsMissingOrEmpty(full); }
            catch (Exception) { return "This folder cannot be opened." + hint; }
            if (!empty && !IsOurInstall(full))
                return "This folder is not empty. A new or empty folder is required, for example " + Path.Combine(full, App.DefaultFolderName) + ".";
            try
            {
                string root = Path.GetPathRoot(full);
                DriveInfo di = new DriveInfo(root);
                if (!di.IsReady) return "Drive " + root + " is not ready.";
                if (di.AvailableFreeSpace < App.NeedMB * 1024L * 1024) return "There is not enough free space on " + root + " (about " + App.NeedMB + " MB required).";
            }
            catch (Exception) { }
            return null;
        }

        // Throws if the folder can't be opened.
        public static bool IsMissingOrEmpty(string dir)
        {
            return !Directory.Exists(dir) || Directory.GetFileSystemEntries(dir).Length == 0;
        }

        static List<string> RecordedFiles(string dir)
        {
            List<string> files = new List<string>();
            foreach (string l in File.ReadAllLines(Path.Combine(dir, App.RecordFile)))
                if (l.StartsWith("file=")) files.Add(l.Substring(5));
            return files;
        }

        // Written before the first game file, so that even an interrupted install can be repaired or removed.
        static void WriteRecord(string target, List<string> files)
        {
            List<string> lines = new List<string>();
            lines.Add(App.RecordHeader);
            lines.Add("version=" + App.Version);
            foreach (string r in files) lines.Add("file=" + r);
            string rec = Path.Combine(target, App.RecordFile), tmp = rec + ".tmp";
            File.WriteAllLines(tmp, lines.ToArray(), Encoding.UTF8);
            if (File.Exists(rec)) { File.SetAttributes(rec, FileAttributes.Normal); File.Replace(tmp, rec, null); }
            else File.Move(tmp, rec);
        }

        // Windows locks a running program: find out before any file is changed.
        static void CheckNotRunning(string dir)
        {
            string exe = Path.Combine(dir, App.GameExe);
            if (!File.Exists(exe)) return;
            try
            {
                File.SetAttributes(exe, FileAttributes.Normal);
                using (File.Open(exe, FileMode.Open, FileAccess.ReadWrite, FileShare.None)) { }
            }
            catch (Exception ex)
            {
                if (!(ex is IOException || ex is UnauthorizedAccessException)) throw;
                throw new SetupError("The game in " + dir + " is in use. The game must be closed before Setup continues.");
            }
        }

        static void TryDelete(string f)
        {
            try { if (File.Exists(f)) { File.SetAttributes(f, FileAttributes.Normal); File.Delete(f); } } catch (Exception) { }
        }

        // Temporary names used while a movie is converted and swapped in.
        static string[] MovieTemps(string mv) { return new[] { mv + ".new", mv + ".new.tmp" }; }

        static void SwapMovie(string tmp, string mv)
        {
            string old = mv + ".old";
            TryDelete(old);
            File.Move(mv, old);
            try { File.Move(tmp, mv); }
            catch (Exception) { File.Move(old, mv); throw; }
            TryDelete(old);
        }

        static void TryShortcut(List<string> warnings, string what, Action make)
        {
            try { make(); }
            catch (Exception ex) { warnings.Add("The " + what + " shortcut could not be created (" + ex.Message.TrimEnd('.') + ")."); }
        }

        public static bool IsOurInstall(string dir)
        {
            string rec = Path.Combine(dir, App.RecordFile);
            try { return File.Exists(rec) && File.ReadAllLines(rec)[0] == App.RecordHeader; }
            catch (Exception) { return false; }
        }

        public static string PreviousInstall()
        {
            using (RegistryKey k = Registry.CurrentUser.OpenSubKey(App.UninstallKey))
            {
                string loc = k == null ? null : k.GetValue("InstallLocation") as string;
                return loc != null && IsOurInstall(loc) ? loc : null;
            }
        }

        // Writes everything; on failure (or cancel) removes what a fresh install wrote. Returns warnings.
        public static List<string> Run(PatchData p, SourceSet src, string target, Options o, Action<string> say,
                                       Action<int> progress, Func<bool> cancelled)
        {
            List<string> warnings = new List<string>();
            string err = CheckTarget(target, src);
            if (err != null) throw new SetupError(err);
            target = Path.GetFullPath(target.Trim()).TrimEnd('\\');
            bool fresh = !IsOurInstall(target), hadFolder = Directory.Exists(target);
            string previous = PreviousInstall();
            bool registering = false, hadGameKey = true;
            CheckNotRunning(target);
            List<string> written = new List<string>();
            List<string> createdDirs = new List<string>();
            long done = 0;
            try
            {
                if (!Directory.Exists(target)) { Directory.CreateDirectory(target); createdDirs.Add(target); }
                say("Installing the English edition ...");
                List<string> record = new List<string>();
                foreach (BaseFile b in p.Base) record.Add(b.Path);
                foreach (FileOp f in p.Files.Values) if (f.OrigSha == null) record.Add(f.Name);
                if (!fresh)
                {
                    // files only an older release installed stay listed, so the uninstaller still removes them
                    HashSet<string> have = new HashSet<string>(record, StringComparer.OrdinalIgnoreCase);
                    foreach (string r in RecordedFiles(target)) if (have.Add(r)) record.Add(r);
                }
                string recPath = Path.Combine(target, App.RecordFile);
                written.Add(recPath + ".tmp");
                written.Add(recPath);
                WriteRecord(target, record);
                // the uninstaller: the same program built without the patch and the movie lettering
                string un = Path.Combine(target, App.UninstallExe);
                using (Stream us = Assembly.GetExecutingAssembly().GetManifestResourceStream("Uninstall.exe"))
                {
                    if (us == null) throw new SetupError("this Setup has no uninstaller inside (build it with tools/oy/release.py)");
                    if (File.Exists(un)) File.SetAttributes(un, FileAttributes.Normal);
                    written.Add(un);
                    File.WriteAllBytes(un, Util.ReadAll(us));
                }
                foreach (BaseFile b in p.Base)
                {
                    if (cancelled()) throw new CancelError();
                    Item it;
                    if (!src.Found.TryGetValue(b.Path, out it)) throw new SetupError(Util.Local(b.Path) + ": this file is missing from the selected copy.");
                    byte[] data = it.Read();
                    if (Util.Sha(data) != b.Sha) throw new SetupError(Util.Local(b.Path) + " changed during the installation (" + it.Where + ").");
                    FileOp f;
                    if (p.Files.TryGetValue(b.Path, out f))
                    {
                        data = f.Rebuild(data);
                        if (Util.Sha(data) != f.NewSha) throw new SetupError(Util.Local(b.Path) + ": the English file could not be built correctly. Setup should be run again; if the error recurs, Setup should be downloaded again.");
                    }
                    Write(target, b.Path, data, written, createdDirs);
                    done += data.Length;
                    progress((int)(done * 60 / p.TotalSize));
                }
                foreach (FileOp f in p.Files.Values)
                {
                    if (f.OrigSha != null) continue;
                    byte[] data = f.Rebuild(null);
                    if (Util.Sha(data) != f.NewSha) throw new SetupError(f.Name + ": the English file could not be built correctly. Setup should be run again; if the error recurs, Setup should be downloaded again.");
                    Write(target, f.Name, data, written, createdDirs);
                }

                HashSet<string> converted = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                int allFrames = 0, before = 0;
                foreach (MovieInfo m in App.Movies) allFrames += m.Frames;
                for (int mi = 0; !o.KeepMovie && mi < App.Movies.Length; mi++)
                {
                    MovieInfo m = App.Movies[mi];
                    if (cancelled()) throw new CancelError();
                    say("Converting the movies for current versions of Windows (" + (mi + 1) + " of " + App.Movies.Length + ") ...");
                    string mv = Path.Combine(target, Util.Local(m.Path)), tmp = mv + ".new";
                    int from = before;
                    before += m.Frames;
                    try
                    {
                        foreach (string t in MovieTemps(mv)) TryDelete(t);
                        MovieHook.Convert(m, mv, tmp, delegate(int pc)
                        {
                            if (cancelled()) throw new CancelError();
                            progress(60 + (from * 100 + Math.Max(0, Math.Min(100, pc)) * m.Frames) * 37 / 100 / allFrames);
                        });
                        SwapMovie(tmp, mv);
                        converted.Add(m.Path);
                    }
                    catch (Exception ex)
                    {
                        foreach (string t in MovieTemps(mv)) TryDelete(t);
                        if (ex is CancelError) throw;
                        warnings.Add(Path.GetFileName(m.Path) + " could not be converted (" + ex.Message + "); the original file was installed, " +
                                     "and the game may close when that movie plays. Running Setup again repeats the conversion.");
                    }
                }

                say("Checking the installed files ...");
                foreach (BaseFile b in p.Base)
                {
                    if (cancelled()) throw new CancelError();
                    if (converted.Contains(b.Path)) continue;
                    FileOp f;
                    string want = p.Files.TryGetValue(b.Path, out f) ? f.NewSha : b.Sha;
                    if (Util.Sha(File.ReadAllBytes(Path.Combine(target, Util.Local(b.Path)))) != want)
                        throw new SetupError(Util.Local(b.Path) + ": the installed file does not match.");
                }
                progress(98);

                if (cancelled()) throw new CancelError();   // from here on Setup finishes
                say("Registering the uninstaller and creating shortcuts ...");
                using (RegistryKey k = Registry.CurrentUser.OpenSubKey(App.GameKey)) hadGameKey = k != null;
                registering = true;
                GameRegistry(target, fresh);
                RegisterUninstall(target, p.TotalSize);
                // shortcuts are a convenience: if Windows or a security tool blocks one, warn and go on
                string exe = Path.Combine(target, App.GameExe), manual = Path.Combine(target, App.Manual);
                TryShortcut(warnings, "Start menu", delegate
                {
                    if (o.StartMenu) Shortcuts.Create(StartMenuLink(), exe, target);
                    else Shortcuts.Delete(StartMenuLink());
                });
                TryShortcut(warnings, "manual's Start menu", delegate
                {
                    if (o.StartMenu && File.Exists(manual))
                        Shortcuts.Create(ManualLink(), manual, target, App.Product + ": player's manual", null);
                    else Shortcuts.Delete(ManualLink());
                });
                TryShortcut(warnings, "desktop", delegate
                {
                    if (o.Desktop) Shortcuts.Create(DesktopLink(), exe, target);
                    else Shortcuts.Delete(DesktopLink());
                });
                progress(100);
                say("Installation complete.");
                return warnings;
            }
            catch (Exception)
            {
                if (fresh)
                {
                    foreach (string w in written) TryDelete(w);
                    if (registering)
                        try
                        {
                            if (previous != null) RegisterUninstall(previous, p.TotalSize);
                            else Registry.CurrentUser.DeleteSubKeyTree(App.UninstallKey, false);
                            if (!hadGameKey) Registry.CurrentUser.DeleteSubKeyTree(App.GameKey, false);
                        }
                        catch (Exception) { }
                    RemoveEmptyDirs(target, hadFolder);
                }
                throw;
            }
        }

        static void Write(string target, string rel, byte[] data, List<string> written, List<string> dirs)
        {
            string dst = Path.Combine(target, Util.Local(rel));
            string d = Path.GetDirectoryName(dst);
            if (!Directory.Exists(d)) { Directory.CreateDirectory(d); dirs.Add(d); }
            if (File.Exists(dst)) File.SetAttributes(dst, FileAttributes.Normal);
            written.Add(dst);
            try { File.WriteAllBytes(dst, data); }
            catch (Exception ex)
            {
                if (!(ex is IOException || ex is UnauthorizedAccessException)) throw;
                int code = Marshal.GetHRForException(ex) & 0xFFFF;
                bool full = code == 112 || code == 39;    // ERROR_DISK_FULL, ERROR_HANDLE_DISK_FULL
                throw new SetupError(Util.Local(rel) + ": the file could not be written (" + ex.Message.TrimEnd('.') + ")." + (full ? "" : " The game may still be running."));
            }
        }

        public static string StartMenuLink()
        {
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), App.ShortcutName);
        }

        public static string ManualLink()
        {
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), App.ManualShortcutName);
        }

        public static string DesktopLink()
        {
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), App.ShortcutName);
        }

        // The game's own settings, as its original installer wrote them: its data folders ("%s" = the district), the
        // opening-hours table and the options.
        static readonly string[] Folders =
        {
            "BGM", @"sounds\BGM", "CLEAN", "clean", "GIRL", @"person\%s\girl", "ENTRANCE", @"item\%s\entrance",
            "EQUITEM", @"item\%s\equitem", "EVENT", @"event\%s", "FLOOR", @"item\%s\floor", "MOVIE", "movie",
            "ORNER", @"person\orner", "SAMPLE", "sample", "SE", @"sounds\se", "SPOT", "spot",
            "TABLEITEM", @"item\%s\TabItem", "UNIFORM", @"item\%s\uniform", "VISITOR", @"person\%s\visitor",
            "WAITER", @"person\%s\waiter", "WALL1", @"item\%s\wall1", "WALL2", @"item\%s\wall2", "MENU", @"menu\%s"
        };

        public static void GameRegistry(string target, bool newInstall)
        {
            using (RegistryKey k = Registry.CurrentUser.CreateSubKey(App.GameKey + @"\Directory"))
            {
                for (int i = 0; i < Folders.Length; i += 2)
                    k.SetValue(Folders[i], target + "\\" + Folders[i + 1], RegistryValueKind.String);
                k.SetValue("IMAGE", target + @"\image;" + target + @"\world", RegistryValueKind.String);
            }
            using (RegistryKey k = Registry.CurrentUser.CreateSubKey(App.GameKey + @"\time"))
            {
                k.SetValue("date", 7, RegistryValueKind.DWord);
                string[] t = { "070000 112959 30", "113000 135959 180", "140000 182959 40", "183000 215959 120",
                               "220000 235959 10", "000000 065959 1" };
                for (int i = 0; i < t.Length; i++) k.SetValue("time" + (i + 1), t[i], RegistryValueKind.String);
            }
            // An update keeps the player's choices: the game saves them when it closes.
            using (RegistryKey k = Registry.CurrentUser.CreateSubKey(App.GameKey + @"\Option"))
            {
                if (newInstall)     // settings left by an earlier copy must not start a new installation without sound
                {
                    k.SetValue("BGM", 1, RegistryValueKind.DWord);
                    k.SetValue("SE", 1, RegistryValueKind.DWord);
                }
                SetDefault(k, "BGM", 1);
                SetDefault(k, "SE", 1);
                SetDefault(k, "Volume", 0);
                SetDefault(k, "Speed", 3);
            }
            // first start in full screen (our display patch: 0 window, 1 maximized, 2 full screen)
            using (RegistryKey k = Registry.CurrentUser.CreateSubKey(App.GameKey + @"\Window")) SetDefault(k, "Display", 2);
        }

        static void SetDefault(RegistryKey k, string name, int value)
        {
            if (k.GetValue(name) == null) k.SetValue(name, value, RegistryValueKind.DWord);
        }

        static void RegisterUninstall(string target, long size)
        {
            using (RegistryKey k = Registry.CurrentUser.CreateSubKey(App.UninstallKey))
            {
                string un = Path.Combine(target, App.UninstallExe);
                k.SetValue("DisplayName", App.Product);
                k.SetValue("DisplayVersion", App.Version);
                k.SetValue("Publisher", App.Publisher);
                k.SetValue("InstallLocation", target);
                k.SetValue("DisplayIcon", Path.Combine(target, App.GameExe) + ",0");
                k.SetValue("UninstallString", "\"" + un + "\" /uninstall");
                k.SetValue("QuietUninstallString", "\"" + un + "\" /uninstall /quiet");
                k.SetValue("InstallDate", DateTime.Now.ToString("yyyyMMdd"));
                k.SetValue("EstimatedSize", (int)(size / 1024 + 600), RegistryValueKind.DWord);
                k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
        }

        // Never follows junctions or links: they can lead outside the install.
        public static void RemoveEmptyDirs(string dir, bool keepTop = false)
        {
            try
            {
                if (!Directory.Exists(dir)) return;
                foreach (string d in Directory.GetDirectories(dir))
                    if ((File.GetAttributes(d) & FileAttributes.ReparsePoint) == 0) RemoveEmptyDirs(d);
                if (!keepTop && Directory.GetFileSystemEntries(dir).Length == 0) Directory.Delete(dir);
            }
            catch (Exception) { }
        }

        // Removes our files, shortcuts, registry entries. Files the player made (saves) are kept. Returns a message.
        public static string Uninstall(string dir, Action<string> say)
        {
            dir = Path.GetFullPath(dir).TrimEnd('\\');
            if (!IsOurInstall(dir)) throw new SetupError(dir + " is not an installation of " + App.Product + ".");
            List<string> files = RecordedFiles(dir);
            // The shortcuts, settings and Windows Apps entry belong to the newest install: leave them if that is another one.
            string current = PreviousInstall();
            bool mine = current == null || string.Equals(Path.GetFullPath(current).TrimEnd('\\'), dir, StringComparison.OrdinalIgnoreCase);
            CheckNotRunning(dir);
            say("Removing the game files ...");
            foreach (string rel in files)
            {
                string f = Path.Combine(dir, Util.Local(rel));
                if (!Util.IsUnder(f, dir)) continue;
                if (f.EndsWith(".avi", StringComparison.OrdinalIgnoreCase))
                {
                    foreach (string t in MovieTemps(f)) TryDelete(t);    // left by an interrupted install
                    TryDelete(f + ".old");
                }
                if (!File.Exists(f)) continue;
                try { File.SetAttributes(f, FileAttributes.Normal); File.Delete(f); }
                catch (Exception ex)
                {
                    if (!(ex is IOException || ex is UnauthorizedAccessException)) throw;
                    throw new SetupError(Util.Local(rel) + " could not be removed (" + ex.Message.TrimEnd('.') + "). The game must be closed before it is removed.");
                }
            }
            if (mine)
            {
                foreach (string link in new[] { StartMenuLink(), ManualLink(), DesktopLink() })
                    try { Shortcuts.Delete(link); } catch (Exception) { }
                Registry.CurrentUser.DeleteSubKeyTree(App.GameKey, false);
                bool empty;
                using (RegistryKey psd = Registry.CurrentUser.OpenSubKey(App.PsdKey))
                    empty = psd != null && psd.SubKeyCount == 0 && psd.ValueCount == 0;
                if (empty) Registry.CurrentUser.DeleteSubKey(App.PsdKey, false);
                Registry.CurrentUser.DeleteSubKeyTree(App.UninstallKey, false);
            }
            string un = Path.Combine(dir, App.UninstallExe);
            for (int i = 0; i < 15 && File.Exists(un); i++)     // it may still be closing after starting this copy
            {
                TryDelete(un);
                if (File.Exists(un)) Thread.Sleep(200);
            }
            TryDelete(Path.Combine(dir, App.RecordFile + ".tmp"));
            File.SetAttributes(Path.Combine(dir, App.RecordFile), FileAttributes.Normal);
            File.Delete(Path.Combine(dir, App.RecordFile));     // last: until here the uninstall can be repeated
            RemoveEmptyDirs(dir);
            if (Directory.Exists(dir))
                return App.Product + " was removed. Files created by the player (such as saved games) were kept in " + dir + ".";
            return App.Product + " was removed.";
        }
    }

    // ---------------------------------------------------------------- shortcuts (IShellLinkW)
    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    class ShellLinkCo { }

    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
    interface IShellLinkW
    {
        void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder f, int cch, IntPtr fd, int flags);
        void GetIDList(out IntPtr pidl);
        void SetIDList(IntPtr pidl);
        void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int cch);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string s);
        void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int cch);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string s);
        void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int cch);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string s);
        void GetHotkey(out short k);
        void SetHotkey(short k);
        void GetShowCmd(out int c);
        void SetShowCmd(int c);
        void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int cch, out int i);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string s, int i);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string s, int r);
        void Resolve(IntPtr hwnd, int flags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string s);
    }

    public static class Shortcuts
    {
        public static void Create(string lnk, string exe, string workDir)
        {
            Create(lnk, exe, workDir, "Play " + App.Name + " in English", exe);
        }

        // icon == null: the target's own icon (for a document, the icon of the program that opens it).
        public static void Create(string lnk, string target, string workDir, string description, string icon)
        {
            IShellLinkW l = (IShellLinkW)new ShellLinkCo();
            l.SetPath(target);
            l.SetWorkingDirectory(workDir);
            l.SetDescription(description);
            if (icon != null) l.SetIconLocation(icon, 0);
            Directory.CreateDirectory(Path.GetDirectoryName(lnk));
            ((System.Runtime.InteropServices.ComTypes.IPersistFile)l).Save(lnk, true);
            Marshal.ReleaseComObject(l);
        }

        public static void Delete(string lnk) { try { if (File.Exists(lnk)) File.Delete(lnk); } catch (Exception) { } }
    }
}
