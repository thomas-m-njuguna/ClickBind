using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Threading;
using System.Windows.Forms;

namespace ClickBind
{
    public sealed class KeyShortcutDef
    {
        public readonly string Id;
        public readonly string Label;
        public readonly char Letter;
        public readonly string[] Keys;
        public readonly uint Modifiers;
        public readonly uint Vk;

        public KeyShortcutDef(string id, string label, char letter)
        {
            Id = id;
            Label = label;
            Letter = letter;
            // Virtual-key codes for A-Z are the upper-case ASCII values.
            Vk = letter;
            // Alt + Shift is only three keys to press, and Alt + Shift + a letter is
            // rarely taken by Windows, browsers or other apps.
            Modifiers = Native.MOD_ALT | Native.MOD_SHIFT;
            Keys = new string[] { "Alt", "Shift", letter.ToString() };
        }
    }

    public static class KeyShortcuts
    {
        private const string SlotPrefix = "slot-";

        // One shortcut per letter the user is allowed to pick.
        public const int MaxSlots = 25;

        // The six shortcuts ClickBind starts with. The user can add more and remove
        // any of them, down to a single shortcut.
        private static readonly char[] Defaults = { 'N', 'C', 'E', 'B', 'T', 'S' };

        // Windows claims Alt + Shift + P in File Explorer (show or hide the details
        // pane), so that letter is not offered. Everything else is free: Windows has
        // no other Alt + Shift + letter shortcut of its own.
        private static readonly Dictionary<char, string> Reserved = new Dictionary<char, string>
        {
            { 'P', "Windows uses Alt + Shift + P in File Explorer for the details pane." }
        };

        /// <summary>Current slot definitions, rebuilt by <see cref="Apply"/>.</summary>
        public static KeyShortcutDef[] Definitions = Build(null, null);

        /// <summary>Rebuilds the slot list from the slots the user keeps.</summary>
        public static void Apply(List<string> slots, Dictionary<string, string> letters)
        {
            Definitions = Build(slots, letters);
        }

        public static bool IsSlot(string id)
        {
            int number;
            return SlotNumber(id, out number);
        }

        public static bool IsReservedLetter(char letter)
        {
            return Reserved.ContainsKey(char.ToUpperInvariant(letter));
        }

        public static bool IsAllowedLetter(char letter)
        {
            char c = char.ToUpperInvariant(letter);
            return c >= 'A' && c <= 'Z' && !Reserved.ContainsKey(c);
        }

        public static string ReservedReason(char letter)
        {
            string reason;
            return Reserved.TryGetValue(char.ToUpperInvariant(letter), out reason) ? reason : string.Empty;
        }

        /// <summary>Every letter the user may pick for a shortcut.</summary>
        public static List<string> AllowedLetters()
        {
            List<string> list = new List<string>();
            for (char c = 'A'; c <= 'Z'; c++)
            {
                if (!Reserved.ContainsKey(c))
                    list.Add(c.ToString());
            }
            return list;
        }

        /// <summary>The id for a new shortcut, or null when every letter is taken.</summary>
        public static string NextFreeId(List<string> slots)
        {
            List<int> used = SlotNumbers(slots);
            if (used.Count >= MaxSlots)
                return null;

            for (int n = 1; n <= MaxSlots + 1; n++)
            {
                if (!used.Contains(n))
                    return SlotPrefix + n;
            }
            return null;
        }

        /// <summary>The first allowed letter no shortcut uses yet.</summary>
        public static char NextLetter(IEnumerable<char> used)
        {
            HashSet<char> taken = new HashSet<char>();
            if (used != null)
            {
                foreach (char c in used)
                    taken.Add(char.ToUpperInvariant(c));
            }

            for (char c = 'A'; c <= 'Z'; c++)
            {
                if (IsAllowedLetter(c) && !taken.Contains(c))
                    return c;
            }
            return 'A';
        }

        public static KeyShortcutDef Find(string id)
        {
            foreach (KeyShortcutDef def in Definitions)
            {
                if (def.Id == id)
                    return def;
            }
            return null;
        }

        public static string KeysText(KeyShortcutDef def)
        {
            return string.Join(" + ", def.Keys);
        }

        private static bool SlotNumber(string id, out int number)
        {
            number = 0;
            if (id == null || !id.StartsWith(SlotPrefix, StringComparison.OrdinalIgnoreCase))
                return false;

            int n;
            if (!int.TryParse(id.Substring(SlotPrefix.Length), out n))
                return false;

            if (n < 1 || n > 1000)
                return false;

            number = n;
            return true;
        }

        /// <summary>The ids ClickBind starts with, used until the user changes them.</summary>
        public static List<string> DefaultSlots()
        {
            List<string> list = new List<string>();
            for (int i = 0; i < Defaults.Length; i++)
                list.Add(SlotPrefix + (i + 1));
            return list;
        }

        private static List<int> SlotNumbers(List<string> slots)
        {
            SortedSet<int> numbers = new SortedSet<int>();
            if (slots != null)
            {
                foreach (string id in slots)
                {
                    int number;
                    if (SlotNumber(id, out number))
                        numbers.Add(number);
                }
            }

            // Fresh settings: start with the six shortcuts ClickBind ships with.
            if (numbers.Count == 0)
            {
                for (int i = 0; i < Defaults.Length; i++)
                    numbers.Add(i + 1);
            }

            List<int> list = new List<int>(numbers);
            if (list.Count > MaxSlots)
                list.RemoveRange(MaxSlots, list.Count - MaxSlots);
            return list;
        }

        private static char FallbackLetter(int index, HashSet<char> used)
        {
            if (index < Defaults.Length && !used.Contains(Defaults[index]))
                return Defaults[index];

            for (char c = 'A'; c <= 'Z'; c++)
            {
                if (IsAllowedLetter(c) && !used.Contains(c))
                    return c;
            }
            return 'A';
        }

        private static KeyShortcutDef[] Build(List<string> slotIds, Dictionary<string, string> letters)
        {
            List<int> slots = SlotNumbers(slotIds);
            KeyShortcutDef[] defs = new KeyShortcutDef[slots.Count];
            HashSet<char> used = new HashSet<char>();

            for (int i = 0; i < slots.Count; i++)
            {
                string id = SlotPrefix + slots[i];
                char letter = '\0';

                string custom;
                if (letters != null && letters.TryGetValue(id, out custom) && !string.IsNullOrEmpty(custom))
                {
                    char c = char.ToUpperInvariant(custom.Trim()[0]);
                    if (IsAllowedLetter(c))
                        letter = c;
                }

                // Two shortcuts can never share a combination.
                if (letter == '\0' || used.Contains(letter))
                    letter = FallbackLetter(i, used);

                used.Add(letter);
                defs[i] = new KeyShortcutDef(id, "Shortcut " + slots[i], letter);
            }

            return defs;
        }
    }

    /// <summary>Hidden window that receives WM_HOTKEY from the UI thread message loop.</summary>
    internal sealed class HotkeyWindow : NativeWindow, IDisposable
    {
        public event Action<int> Pressed;

        public HotkeyWindow()
        {
            CreateHandle(new CreateParams());
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == Native.WM_HOTKEY)
            {
                Action<int> handler = Pressed;
                if (handler != null)
                    handler(m.WParam.ToInt32());
                return;
            }
            base.WndProc(ref m);
        }

        public void Dispose()
        {
            if (Handle != IntPtr.Zero)
                DestroyHandle();
        }
    }

    public sealed class HotkeyManager : IDisposable
    {
        private readonly HotkeyWindow _window = new HotkeyWindow();
        private readonly Dictionary<int, string> _targets = new Dictionary<int, string>();
        private readonly List<string> _unavailable = new List<string>();
        private Action<string> _reportError;

        public HotkeyManager()
        {
            _window.Pressed += OnPressed;
        }

        public List<string> Unavailable
        {
            get { return new List<string>(_unavailable); }
        }

        /// <summary>
        /// Registers every assigned shortcut. Unassigned slots keep their keys free.
        /// </summary>
        public void Apply(Dictionary<string, string> targets, Action<string> reportError)
        {
            _reportError = reportError;
            _unavailable.Clear();
            _targets.Clear();

            foreach (int id in new List<int>(_registeredIds))
                Native.UnregisterHotKey(_window.Handle, id);
            _registeredIds.Clear();

            for (int i = 0; i < KeyShortcuts.Definitions.Length; i++)
            {
                KeyShortcutDef def = KeyShortcuts.Definitions[i];
                string target;
                if (targets == null || !targets.TryGetValue(def.Id, out target) || string.IsNullOrEmpty(target) || target.Trim().Length == 0)
                    continue;

                int slot = i + 1;
                if (!Native.RegisterHotKey(_window.Handle, slot, def.Modifiers | Native.MOD_NOREPEAT, def.Vk))
                {
                    _unavailable.Add(def.Id);
                    continue;
                }

                _registeredIds.Add(slot);
                _targets[slot] = target.Trim();
            }
        }

        private readonly List<int> _registeredIds = new List<int>();

        private void OnPressed(int id)
        {
            string target;
            if (!_targets.TryGetValue(id, out target))
                return;

            ThreadPool.QueueUserWorkItem(delegate { Launch(target); });
        }

        private void Launch(string target)
        {
            try
            {
                ProcessStartInfo info = new ProcessStartInfo(target);
                info.UseShellExecute = true;
                Process.Start(info);
            }
            catch (Exception ex)
            {
                Action<string> report = _reportError;
                if (report != null)
                {
                    string message = "Could not start \"" + target + "\": " + ex.Message;
                    if (message.Length > 220)
                        message = message.Substring(0, 217) + "...";
                    report(message);
                }
            }
        }

        public void Dispose()
        {
            foreach (int id in _registeredIds)
                Native.UnregisterHotKey(_window.Handle, id);
            _registeredIds.Clear();
            _targets.Clear();
            _window.Dispose();
        }
    }
}
