// The opening and the ending movie are Indeo 3, which today's Windows can't play. Setup installs the original files, then
// writes converted copies (Microsoft Video 1, with the lettering in English) and swaps them in. If that fails, the
// original stays and Setup reports a warning; the install itself does not fail.
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using BistroEnglish.Video;

namespace OnlyYouSetup
{
    public static class MovieHook
    {
        static Dictionary<string, MovieEdit> edits;

        // progress: 0..100. Throws on failure.
        public static void Convert(MovieInfo m, string srcPath, string dstPath, Action<int> progress)
        {
            if (edits == null)
                using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("movies.dat"))
                    edits = s == null ? new Dictionary<string, MovieEdit>() : MovieEdit.Load(s);
            MovieEdit edit;         // null: a movie without lettering to change
            edits.TryGetValue(System.IO.Path.GetFileName(m.Path).ToUpperInvariant(), out edit);
            MovieConvertResult r = IndeoMovieConverter.Convert(srcPath, dstPath, null, edit,
                delegate(int done, int total) { if (total > 0) progress((int)(done * 100L / total)); });
            if (r.VideoFrames != m.Frames || IndeoMovieConverter.IsIndeo3(dstPath))
                throw new InvalidDataException("the converted movie has " + r.VideoFrames + " frames, expected " + m.Frames);
        }
    }
}
