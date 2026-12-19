// fstc — FST 方言 FST/1.1.2 解析器 / 转换器
// 目标框架：.NET Framework 4.8（C# 5 语法，内置 csc 可直接编译）
//
// 命令：
//   fstc check <file> [--var k=v] [--pathbase exe|file]
//   fstc json  <file> [--var k=v] [--pathbase exe|file] [--pretty]
//   fstc dump  <file> [--var k=v] [--pathbase exe|file]
//
// 方言：FST/1.1.2（兼容读取 FST/1.x）
//   - !var 变量（含保留变量 pathbase）
//   - _:   匿名映射（子项名 = ID）
//   - item: 对象数组（FST/1 兼容）
//   - 裸键允许 - 和 .；普通块重复标量键追加为数组；映射内重复键报错
//   - fint：1f = 1000，2.5f = 2500（十进制字符串移位，不做浮点乘法）

using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace Fstc
{
    enum Kind
    {
        Scalar,
        List,
        Block,
        Map,
        ItemList
    }

    sealed class Node
    {
        public string Name;
        public Kind Kind;
        public object Value;
        public string Raw;
        public List<object> Values = new List<object>();
        public List<string> RawValues = new List<string>();
        public List<Node> Children = new List<Node>();
        public List<Node> Items = new List<Node>();
        public Dictionary<string, Node> Index = new Dictionary<string, Node>(StringComparer.Ordinal);

        public Node(string name, Kind kind)
        {
            Name = name;
            Kind = kind;
        }

        public Node Find(string name)
        {
            Node n;
            return Index.TryGetValue(name, out n) ? n : null;
        }
    }

    sealed class FstException : Exception
    {
        public FstException(string message) : base(message) { }
    }

    sealed class Line
    {
        public int Indent;
        public string Text;
        public int No;

        public Line(int indent, string text, int no)
        {
            Indent = indent;
            Text = text;
            No = no;
        }
    }

    sealed class Parser
    {
        readonly string _path;
        readonly string _dir;
        bool _useFileBase;
        readonly Dictionary<string, string> _vars;
        readonly HashSet<string> _stack;
        readonly List<string> _warnings = new List<string>();
        int _indentWidth = 4;

        public Node Root;

        public Parser(string path, Dictionary<string, string> inheritedVars, bool useFileBase, HashSet<string> stack)
        {
            _path = Path.GetFullPath(path);
            _dir = Path.GetDirectoryName(_path);
            _useFileBase = useFileBase;
            _vars = new Dictionary<string, string>(StringComparer.Ordinal);
            if (inheritedVars != null)
            {
                foreach (KeyValuePair<string, string> kv in inheritedVars) _vars[kv.Key] = kv.Value;
            }
            _stack = stack;
            _vars["__file__"] = _path;
            _vars["__dir__"] = _dir;
        }

        public List<string> Warnings
        {
            get { return _warnings; }
        }

        public static List<string> LastWarnings = new List<string>();
        public static Dictionary<string, string> CliVars = new Dictionary<string, string>(StringComparer.Ordinal);

        public static Node Parse(string path, Dictionary<string, string> cliVars, bool useFileBase, HashSet<string> stack)
        {
            Parser p = new Parser(path, cliVars, useFileBase, stack);
            p.Run();
            LastWarnings = p.Warnings;
            return p.Root;
        }

        void Warn(int lineNo, string msg)
        {
            _warnings.Add(string.Format("{0}:{1}: {2}", _path, lineNo, msg));
        }

        void Error(int lineNo, string msg)
        {
            throw new FstException(string.Format("{0}:{1}: {2}", _path, lineNo, msg));
        }

        void Run()
        {
            if (_stack.Contains(_path)) throw new FstException("Include 循环: " + _path);
            _stack.Add(_path);

            string text = File.ReadAllText(_path, Encoding.UTF8);
            string[] raw = text.Replace("\r\n", "\n").Replace('\r', '\n').Split('\n');

            List<Line> lines = new List<Line>();
            Dictionary<string, string> fileVars = new Dictionary<string, string>(StringComparer.Ordinal);

            for (int i = 0; i < raw.Length; i++)
            {
                string s = StripComment(raw[i]);

                // 指令（任意位置都接受，未知识别为警告）；指令行同样支持注释。
                string t = s.Trim();
                if (Regex.IsMatch(t, @"^FST/\d+(\.\d+)*$"))
                {
                    continue; // 版本头
                }
                if (t.StartsWith("!"))
                {
                    HandleDirective(t, i + 1, fileVars);
                    continue;
                }

                if (s.Trim().Length == 0) continue;

                int indent = 0;
                int j = 0;
                while (j < s.Length && (s[j] == ' ' || s[j] == '\t'))
                {
                    indent += s[j] == '\t' ? _indentWidth : 1;
                    j++;
                }
                lines.Add(new Line(indent, s.Substring(j).TrimEnd(), i + 1));
            }

            // 文件级变量覆盖继承变量
            foreach (KeyValuePair<string, string> kv in fileVars) _vars[kv.Key] = kv.Value;
            // 命令行变量优先级最高
            foreach (KeyValuePair<string, string> kv in CliVars) _vars[kv.Key] = kv.Value;

            // pathbase 决定 Include 与相对路径的基准
            bool fileBase = _useFileBase;
            string pb;
            if (_vars.TryGetValue("pathbase", out pb))
            {
                if (string.Equals(pb, "file", StringComparison.OrdinalIgnoreCase)) fileBase = true;
                else if (string.Equals(pb, "exe", StringComparison.OrdinalIgnoreCase)) fileBase = false;
                else throw new FstException(_path + ": pathbase 只能是 exe 或 file，收到: " + pb);
            }
            _useFileBase = fileBase;

            Root = new Node("", Kind.Block);
            int pos = 0;
            pos = ParseChildren(Root, -1, lines, pos);
            ProcessIncludes();

            _stack.Remove(_path);
        }

        // Include: 先把被包含文件当默认值，再用本文件覆盖
        void ProcessIncludes()
        {
            Node inc = Root.Find("Include");
            if (inc == null) return;

            List<string> files = new List<string>();
            if (inc.Kind == Kind.List)
            {
                foreach (string r in inc.RawValues) files.Add(Unquote(r));
            }
            else if (inc.Kind == Kind.Scalar && inc.Raw != null)
            {
                files.Add(Unquote(inc.Raw));
            }

            foreach (string rel in files)
            {
                string full = ResolvePath(rel);
                if (!File.Exists(full)) throw new FstException(_path + ": Include 文件不存在: " + full);
                Node sub = Parser.Parse(full, _vars, _useFileBase, _stack);
                MergeDefaults(Root, sub);
            }

            Root.Children.Remove(inc);
            Root.Index.Remove("Include");
        }

        static void MergeDefaults(Node target, Node source)
        {
            foreach (Node s in source.Children)
            {
                Node t = target.Find(s.Name);
                if (t == null)
                {
                    target.Index[s.Name] = s;
                    target.Children.Add(s);
                    continue;
                }
                if ((t.Kind == Kind.Block || t.Kind == Kind.Map) && s.Kind == t.Kind)
                {
                    MergeDefaults(t, s);
                }
                else if (t.Kind == Kind.ItemList && s.Kind == Kind.ItemList)
                {
                    t.Items.InsertRange(0, s.Items);
                }
                // 其余情况保留本文件的值
            }
        }

        void HandleDirective(string t, int lineNo, Dictionary<string, string> fileVars)
        {
            if (t.StartsWith("!indent=") || t.StartsWith("!indent ="))
            {
                string v = t.Substring(t.IndexOf('=') + 1).Trim();
                int n;
                if (!int.TryParse(v, out n) || n < 1 || n > 8) Error(lineNo, "!indent 必须是 1~8，收到: " + v);
                _indentWidth = n;
                return;
            }
            if (t.StartsWith("!var "))
            {
                string body = t.Substring(5).Trim();
                int eq = FindTopEquals(body);
                if (eq <= 0) Error(lineNo, "!var 需要 name=value");
                string name = body.Substring(0, eq).Trim();
                string val = body.Substring(eq + 1).Trim();
                if (name.Length == 0) Error(lineNo, "!var 变量名为空");
                fileVars[name] = Unquote(val);
                return;
            }
            // 未知指令忽略（与卡巴拉/温压鼠行为一致）
            Warn(lineNo, "未知指令已忽略: " + t);
        }

        // ---------------------------------------------------------------- 行解析

        int ParseChildren(Node parent, int parentLevel, List<Line> lines, int pos)
        {
            if (pos >= lines.Count) return pos;
            int level = lines[pos].Indent;
            if (level <= parentLevel) return pos;

            while (pos < lines.Count && lines[pos].Indent == level)
            {
                pos = ParseStatement(parent, lines[pos], lines, pos + 1);
            }
            return pos;
        }

        int ParseStatement(Node parent, Line line, List<Line> lines, int next)
        {
            bool isBlock = line.Text.TrimEnd().EndsWith(":", StringComparison.Ordinal);
            int result = ParseStatementInner(parent, line, lines, next);
            if (!isBlock && result < lines.Count && lines[result].Indent > line.Indent)
                Error(line.No, "缩进错误：上一行不是块，下一行却缩进更深");
            return result;
        }

        int ParseStatementInner(Node parent, Line line, List<Line> lines, int next)
        {
            string text = line.Text;
            int colon = FindTopColon(text);

            // 1) 块头：以冒号结尾
            if (colon > 0 && colon == text.Length - 1)
            {
                string name = text.Substring(0, colon).Trim();
                Node child = NewContainer(parent, name, line);
                return ParseChildren(child, line.Indent, lines, next);
            }

            // 2) 带内容的块头 / 内联 / 数组
            if (colon > 0)
            {
                string name = text.Substring(0, colon).Trim();
                string rest = text.Substring(colon + 1).Trim();

                if (rest.Length > 0)
                {
                    if (parent.Kind == Kind.Map && !HasTopEquals(rest))
                    {
                        // 映射里的标量条目：name: value
                        AddScalar(parent, name, rest, line);
                        return next;
                    }
                    if (HasTopEquals(rest))
                    {
                        Node child = NewContainer(parent, name, line);
                        ParseInline(child, rest, line);
                        return next;
                    }
                    AddList(parent, name, rest, line);
                    return next;
                }
            }

            // 3) 纯键值行（可多个）
            ParseKvLine(parent, text, line);
            return next;
        }

        void ParseInline(Node parent, string text, Line line)
        {
            int colon = FindTopColon(text);
            if (colon > 0 && HasTopEquals(text.Substring(colon + 1)))
            {
                string name = text.Substring(0, colon).Trim();
                string rest = text.Substring(colon + 1).Trim();
                Node child = NewContainer(parent, name, line);
                ParseKvLine(child, rest, line);
                return;
            }
            ParseKvLine(parent, text, line);
        }

        void ParseKvLine(Node parent, string text, Line line)
        {
            List<string> tokens = SplitTop(text);
            foreach (string tok in tokens)
            {
                int eq = FindTopEquals(tok);
                if (eq <= 0) Error(line.No, "无法解析的片段: " + tok);
                string key = tok.Substring(0, eq).Trim();
                string val = tok.Substring(eq + 1).Trim();
                AddScalar(parent, key, val, line);
            }
        }

        // ---------------------------------------------------------------- 结构操作

        Node NewContainer(Node parent, string name, Line line)
        {
            if (parent.Kind == Kind.Map)
            {
                if (parent.Index.ContainsKey(name)) Error(line.No, "映射内重复键: " + name);
                Node entry = new Node(name, Kind.Block);
                parent.Index[name] = entry;
                parent.Children.Add(entry);
                return entry;
            }

            if (name == "item")
            {
                Node list = parent.Find("item");
                if (list == null)
                {
                    list = new Node("item", Kind.ItemList);
                    parent.Index["item"] = list;
                    parent.Children.Add(list);
                }
                else if (list.Kind != Kind.ItemList)
                {
                    Error(line.No, "item 已被定义为非列表节点");
                }
                Node item = new Node("item", Kind.Block);
                list.Items.Add(item);
                return item;
            }

            if (name == "_")
            {
                Node map = parent.Find("__map__");
                if (map == null)
                {
                    map = new Node("__map__", Kind.Map);
                    parent.Index["__map__"] = map;
                    parent.Children.Add(map);
                }
                return map;
            }

            Node existing = parent.Find(name);
            if (existing != null) Error(line.No, "重复的块: " + name + "（同一作用域内块名必须唯一）");

            Node child = new Node(name, Kind.Block);
            parent.Index[name] = child;
            parent.Children.Add(child);
            return child;
        }

        void AddScalar(Node parent, string name, string rawValue, Line line)
        {
            string probe = rawValue.Trim();
            if (Regex.IsMatch(probe, @"^-?\d+\.\d+f$"))
            {
                long probeValue;
                if (!TryParseFint(probe, out probeValue))
                    Error(line.No, "fint 小数位不能超过 3 位: " + probe);
            }
            string value = Substitute(rawValue, line);
            bool isFint;
            object v = Infer(value, out isFint);

            Node existing = parent.Find(name);
            if (existing == null)
            {
                Node n = new Node(name, Kind.Scalar);
                n.Value = v;
                n.Raw = rawValue;
                parent.Index[name] = n;
                parent.Children.Add(n);
                return;
            }

            if (parent.Kind == Kind.Map)
            {
                Error(line.No, "映射内重复键: " + name);
            }

            if (existing.Kind == Kind.List)
            {
                existing.Values.Add(v);
                existing.RawValues.Add(rawValue);
                return;
            }
            if (existing.Kind == Kind.Scalar)
            {
                existing.Kind = Kind.List;
                existing.Values.Add(existing.Value);
                existing.RawValues.Add(existing.Raw);
                existing.Values.Add(v);
                existing.RawValues.Add(rawValue);
                existing.Value = null;
                return;
            }
            Error(line.No, "键 " + name + " 已作为块存在，不能再赋值");
        }

        void AddList(Node parent, string name, string rest, Line line)
        {
            List<string> tokens = rest.Trim() == "[]" ? new List<string>() : SplitTop(rest);
            Node existing = parent.Find(name);
            if (existing == null)
            {
                Node n = new Node(name, Kind.List);
                foreach (string t in tokens)
                {
                    string s = Substitute(t, line);
                    bool isFint;
                    n.Values.Add(Infer(s, out isFint));
                    n.RawValues.Add(t);
                }
                parent.Index[name] = n;
                parent.Children.Add(n);
                return;
            }
            if (existing.Kind == Kind.List)
            {
                foreach (string t in tokens)
                {
                    string s = Substitute(t, line);
                    bool isFint;
                    existing.Values.Add(Infer(s, out isFint));
                    existing.RawValues.Add(t);
                }
                return;
            }
            Error(line.No, "键 " + name + " 已存在，不能写成数组");
        }

        // ---------------------------------------------------------------- 值处理

        string Substitute(string raw, Line line)
        {
            if (raw.IndexOf("${", StringComparison.Ordinal) < 0) return raw;

            StringBuilder sb = new StringBuilder();
            int i = 0;
            while (i < raw.Length)
            {
                if (raw[i] == '\\' && i + 2 < raw.Length && raw[i + 1] == '$' && raw[i + 2] == '{')
                {
                    sb.Append("${");
                    i += 3;
                    continue;
                }
                if (raw[i] == '$' && i + 1 < raw.Length && raw[i + 1] == '{')
                {
                    int end = raw.IndexOf('}', i + 2);
                    if (end < 0) Error(line.No, "变量引用缺少 }: " + raw);
                    string name = raw.Substring(i + 2, end - i - 2);
                    string val;
                    if (!_vars.TryGetValue(name, out val)) Error(line.No, "未定义变量: " + name);
                    sb.Append(val);
                    i = end + 1;
                    continue;
                }
                sb.Append(raw[i]);
                i++;
            }
            return sb.ToString();
        }

        static object Infer(string raw, out bool isFint)
        {
            isFint = false;
            string s = raw.Trim();
            if (s.Length >= 2 &&
                ((s[0] == '\'' && s[s.Length - 1] == '\'') || (s[0] == '"' && s[s.Length - 1] == '"')))
            {
                return Unescape(s.Substring(1, s.Length - 2));
            }

            string low = s.ToLowerInvariant();
            if (low == "true" || low == "yes" || low == "on") return true;
            if (low == "false" || low == "no" || low == "off") return false;
            if (low == "null") return null;

            long iv;
            if (long.TryParse(s, NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out iv)) return iv;

            long fv;
            if (TryParseFint(s, out fv))
            {
                isFint = true;
                return fv;
            }

            // 真正的浮点：普通小数，或显式 d 后缀（1.5 / 1.5d / -0.125e3d）
            if (LooksLikeFloat(s))
            {
                string numeric = s;
                if (numeric.EndsWith("d", StringComparison.OrdinalIgnoreCase)) numeric = numeric.Substring(0, numeric.Length - 1);
                double dv;
                if (double.TryParse(numeric, NumberStyles.Float, CultureInfo.InvariantCulture, out dv)) return dv;
            }
            return Unescape(s);
        }

        static bool LooksLikeFloat(string s)
        {
            return Regex.IsMatch(s, @"^-?(\d+\.\d+|\d+\.?\d*[eE][+-]?\d+)([eE][+-]?\d+)?d?$");
        }

        // fint：1f = 1000，2.5f = 2500。按十进制字符串移位，禁止浮点乘法。
        static bool TryParseFint(string s, out long value)
        {
            value = 0;
            Match m = Regex.Match(s, @"^(-?)(\d+)(?:\.(\d{1,3}))?f$");
            if (!m.Success) return false;

            string sign = m.Groups[1].Value;
            string intPart = m.Groups[2].Value;
            string frac = m.Groups[3].Value;
            while (frac.Length < 3) frac += "0";

            long ip;
            if (!long.TryParse(intPart, out ip)) return false;
            long fp;
            if (!long.TryParse(frac.Length == 0 ? "0" : frac, out fp)) return false;

            value = ip * 1000 + fp;
            if (sign == "-") value = -value;
            return true;
        }

        static string Unquote(string s)
        {
            string t = s.Trim();
            if (t.Length >= 2 && ((t[0] == '\'' && t[t.Length - 1] == '\'') || (t[0] == '"' && t[t.Length - 1] == '"')))
            {
                return Unescape(t.Substring(1, t.Length - 2));
            }
            return t;
        }

        static string Unescape(string s)
        {
            StringBuilder sb = new StringBuilder(s.Length);
            for (int i = 0; i < s.Length; i++)
            {
                if (s[i] == '\\' && i + 1 < s.Length)
                {
                    char n = s[i + 1];
                    if (n == '\\' || n == '\'' || n == '"') { sb.Append(n); i++; continue; }
                    if (n == '$') { sb.Append('$'); i++; continue; }
                }
                sb.Append(s[i]);
            }
            return sb.ToString();
        }

        // ---------------------------------------------------------------- 词法辅助

        static string StripComment(string s)
        {
            char quote = '\0';
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (quote != '\0')
                {
                    if (c == '\\') { i++; continue; }
                    if (c == quote) quote = '\0';
                    continue;
                }
                if (c == '\'' || c == '"') { quote = c; continue; }
                if (c == '#' && (i == 0 || char.IsWhiteSpace(s[i - 1]))) return s.Substring(0, i);
                // // 注释仅在行首或前置空白后生效，避免截断 https:// 与 foo//bar。
                if (c == '/' && i + 1 < s.Length && s[i + 1] == '/' &&
                    (i == 0 || char.IsWhiteSpace(s[i - 1]))) return s.Substring(0, i);
            }
            return s;
        }

        // 第一个"顶层"冒号（引号外），遇到 = 则视为键值行返回 -1
        static int FindTopColon(string s)
        {
            char quote = '\0';
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (quote != '\0')
                {
                    if (c == '\\') { i++; continue; }
                    if (c == quote) quote = '\0';
                    continue;
                }
                if (c == '\'' || c == '"') { quote = c; continue; }
                if (c == '=') return -1;
                if (c == ':') return i;
            }
            return -1;
        }

        static int FindTopEquals(string s)
        {
            char quote = '\0';
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (quote != '\0')
                {
                    if (c == '\\') { i++; continue; }
                    if (c == quote) quote = '\0';
                    continue;
                }
                if (c == '\'' || c == '"') { quote = c; continue; }
                if (c == '=') return i;
            }
            return -1;
        }

        static bool HasTopEquals(string s)
        {
            return FindTopEquals(s) > 0;
        }

        static List<string> SplitTop(string s)
        {
            List<string> parts = new List<string>();
            StringBuilder cur = new StringBuilder();
            char quote = '\0';
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (quote != '\0')
                {
                    cur.Append(c);
                    if (c == '\\' && i + 1 < s.Length) { cur.Append(s[i + 1]); i++; continue; }
                    if (c == quote) quote = '\0';
                    continue;
                }
                if (c == '\'' || c == '"') { quote = c; cur.Append(c); continue; }
                if (char.IsWhiteSpace(c))
                {
                    if (cur.Length > 0) { parts.Add(cur.ToString()); cur.Length = 0; }
                    continue;
                }
                cur.Append(c);
            }
            if (cur.Length > 0) parts.Add(cur.ToString());
            return parts;
        }

        public string ResolvePath(string raw)
        {
            string p = raw.Trim();
            if (p.StartsWith("~/"))
            {
                p = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), p.Substring(2));
            }
            if (!Path.IsPathRooted(p))
            {
                string baseDir = _useFileBase ? _dir : AppDomain.CurrentDomain.BaseDirectory;
                p = Path.Combine(baseDir, p);
            }
            return Path.GetFullPath(p);
        }
    }

    // ------------------------------------------------------------------ 输出

    sealed class JsonWriter
    {
        public static string Write(Node root, bool pretty)
        {
            StringBuilder sb = new StringBuilder();
            WriteObject(root, sb, pretty, 0);
            return sb.ToString();
        }

        static void WriteObject(Node node, StringBuilder sb, bool pretty, int depth)
        {
            sb.Append('{');
            bool first = true;
            foreach (Node child in node.Children)
            {
                if (child.Kind == Kind.Map)
                {
                    foreach (Node entry in child.Children)
                    {
                        if (!first) sb.Append(',');
                        first = false;
                        NewLine(sb, pretty, depth + 1);
                        WriteString(entry.Name, sb);
                        sb.Append(pretty ? ": " : ":");
                        WriteNode(entry, sb, pretty, depth + 1);
                    }
                    continue;
                }
                if (!first) sb.Append(',');
                first = false;
                NewLine(sb, pretty, depth + 1);
                WriteString(child.Name, sb);
                sb.Append(pretty ? ": " : ":");
                WriteNode(child, sb, pretty, depth + 1);
            }
            if (!first) NewLine(sb, pretty, depth);
            sb.Append('}');
        }

        static void WriteNode(Node node, StringBuilder sb, bool pretty, int depth)
        {
            switch (node.Kind)
            {
                case Kind.Scalar:
                    WriteScalar(node.Value, sb);
                    break;
                case Kind.List:
                    sb.Append('[');
                    for (int i = 0; i < node.Values.Count; i++)
                    {
                        if (i > 0) sb.Append(pretty ? ", " : ",");
                        WriteScalar(node.Values[i], sb);
                    }
                    sb.Append(']');
                    break;
                case Kind.Block:
                case Kind.Map:
                    WriteObject(node, sb, pretty, depth);
                    break;
                case Kind.ItemList:
                    sb.Append('[');
                    for (int i = 0; i < node.Items.Count; i++)
                    {
                        if (i > 0) sb.Append(',');
                        NewLine(sb, pretty, depth + 1);
                        WriteObject(node.Items[i], sb, pretty, depth + 1);
                    }
                    if (node.Items.Count > 0) NewLine(sb, pretty, depth);
                    sb.Append(']');
                    break;
            }
        }

        static void NewLine(StringBuilder sb, bool pretty, int depth)
        {
            if (!pretty) return;
            sb.Append('\n');
            sb.Append(new string(' ', depth * 2));
        }

        static void WriteScalar(object v, StringBuilder sb)
        {
            if (v == null) { sb.Append("null"); return; }
            if (v is bool) { sb.Append(((bool)v) ? "true" : "false"); return; }
            if (v is double)
            {
                double d = (double)v;
                if (double.IsNaN(d) || double.IsInfinity(d)) { sb.Append("null"); return; }
                sb.Append(d.ToString("R", CultureInfo.InvariantCulture));
                return;
            }
            if (v is long) { sb.Append(((long)v).ToString(CultureInfo.InvariantCulture)); return; }
            if (v is int) { sb.Append(((int)v).ToString(CultureInfo.InvariantCulture)); return; }
            WriteString(Convert.ToString(v, CultureInfo.InvariantCulture), sb);
        }

        static void WriteString(string s, StringBuilder sb)
        {
            sb.Append('"');
            foreach (char c in s)
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < 0x20) sb.Append("\\u").Append(((int)c).ToString("x4"));
                        else sb.Append(c);
                        break;
                }
            }
            sb.Append('"');
        }
    }

    sealed class FstWriter
    {
        public static string Dump(Node root)
        {
            StringBuilder sb = new StringBuilder();
            sb.Append("FST/1.1.2\n\n");
            WriteChildren(root, sb, 0);
            return sb.ToString();
        }

        static void WriteChildren(Node node, StringBuilder sb, int depth)
        {
            foreach (Node child in node.Children)
            {
                if (child.Kind == Kind.Map)
                {
                    Indent(sb, depth);
                    sb.Append("_:\n");
                    WriteChildren(child, sb, depth + 1);
                    continue;
                }
                if (child.Kind == Kind.ItemList)
                {
                    foreach (Node item in child.Items)
                    {
                        Indent(sb, depth);
                        sb.Append("item:\n");
                        WriteChildren(item, sb, depth + 1);
                    }
                    continue;
                }
                switch (child.Kind)
                {
                    case Kind.Scalar:
                        Indent(sb, depth);
                        sb.Append(Key(child.Name)).Append('=').Append(ScalarText(child.Value, child.Raw)).Append('\n');
                        break;
                    case Kind.List:
                        Indent(sb, depth);
                        sb.Append(Key(child.Name)).Append(':');
                        if (child.Values.Count == 0) sb.Append(" []");
                        for (int i = 0; i < child.Values.Count; i++)
                            sb.Append(' ').Append(ScalarText(child.Values[i], child.RawValues[i]));
                        sb.Append('\n');
                        break;
                    case Kind.Block:
                        Indent(sb, depth);
                        sb.Append(Key(child.Name)).Append(":\n");
                        WriteChildren(child, sb, depth + 1);
                        break;
                }
            }
        }

        static void Indent(StringBuilder sb, int depth)
        {
            sb.Append(new string(' ', depth * 4));
        }

        static string ScalarText(object value, string raw)
        {
            if (value == null) return "null";
            if (value is bool) return ((bool)value) ? "true" : "false";
            if (value is long)
            {
                if (raw != null && Regex.IsMatch(raw.Trim(), @"^-?\d+(\.\d{1,3})?f$")) return raw.Trim();
                return ((long)value).ToString(CultureInfo.InvariantCulture);
            }
            if (value is double)
            {
                if (raw != null && LooksNumeric(raw.Trim())) return raw.Trim();
                return ((double)value).ToString("R", CultureInfo.InvariantCulture);
            }
            return Quote(Convert.ToString(value, CultureInfo.InvariantCulture));
        }

        static string Quote(string s)
        {
            if (s == null) s = "";
            if (s.Length == 0) return "''";
            if (LooksNumeric(s)) return s;
            bool safe = Regex.IsMatch(s, @"^[A-Za-z0-9_.:/\\-]+$")
                        && !Regex.IsMatch(s, "^(true|false|yes|no|on|off|null)$");
            if (safe) return s;
            return "'" + s.Replace("\\", "\\\\").Replace("'", "\\'") + "'";
        }

        static bool LooksNumeric(string s)
        {
            return Regex.IsMatch(s, @"^-?(\d+|\d+\.\d+|\d+\.?\d*[eE][+-]?\d+)([eE][+-]?\d+)?[fd]?$");
        }

        static string Key(string name)
        {
            if (Regex.IsMatch(name, "^[A-Za-z0-9_.-]+$")) return name;
            return "'" + name.Replace("'", "\\'") + "'";
        }
    }

    // ------------------------------------------------------------------ CLI

    static class Program
    {
        static int Main(string[] args)
        {
            Console.OutputEncoding = Encoding.UTF8;

            if (args.Length == 0 || args[0] == "-h" || args[0] == "--help")
            {
                Usage();
                return 0;
            }

            string cmd = args[0];
            string file = null;
            string secondFile = null;
            bool pretty = false;
            bool? forceFileBase = null;
            Dictionary<string, string> cliVars = new Dictionary<string, string>(StringComparer.Ordinal);

            for (int i = 1; i < args.Length; i++)
            {
                string a = args[i];
                if (a == "--pretty") { pretty = true; continue; }
                if (a == "--pathbase")
                {
                    if (i + 1 >= args.Length) { Console.Error.WriteLine("error: --pathbase 需要 exe|file"); return 2; }
                    string v = args[++i];
                    if (v == "file") forceFileBase = true;
                    else if (v == "exe") forceFileBase = false;
                    else { Console.Error.WriteLine("error: --pathbase 只能是 exe 或 file"); return 2; }
                    continue;
                }
                if (a == "--var")
                {
                    if (i + 1 >= args.Length) { Console.Error.WriteLine("error: --var 需要 k=v"); return 2; }
                    string kv = args[++i];
                    int eq = kv.IndexOf('=');
                    if (eq <= 0) { Console.Error.WriteLine("error: --var 需要 k=v"); return 2; }
                    cliVars[kv.Substring(0, eq)] = kv.Substring(eq + 1);
                    continue;
                }
                if (a.StartsWith("--")) { Console.Error.WriteLine("error: 未知参数 " + a); return 2; }
                if (file == null) file = a;
                else if (secondFile == null && cmd == "from-json") secondFile = a;
                else { Console.Error.WriteLine("error: 多余的参数 " + a); return 2; }
            }

            if (file == null) { Console.Error.WriteLine("error: 缺少文件参数"); return 2; }
            if (cmd == "from-json" && secondFile == null) { Console.Error.WriteLine("error: from-json 需要输入 JSON 和输出 FST 两个路径"); return 2; }
            if (cmd != "check" && cmd != "json" && cmd != "dump" && cmd != "from-json")
            {
                Console.Error.WriteLine("error: 未知命令 " + cmd);
                return 2;
            }

            try
            {
                if (cmd == "from-json")
                {
                    string jsonText = File.ReadAllText(file, Encoding.UTF8);
                    JavaScriptSerializer serializer = new JavaScriptSerializer();
                    object data = serializer.DeserializeObject(jsonText);
                    IDictionary<string, object> map = data as IDictionary<string, object>;
                    if (map == null) throw new FstException("JSON 根节点必须是对象");
                    Node jsonRoot = JsonObjectToNode("", map);
                    string fstText = FstWriter.Dump(jsonRoot);
                    string output = Path.GetFullPath(secondFile);
                    string outputDir = Path.GetDirectoryName(output);
                    if (!Directory.Exists(outputDir)) Directory.CreateDirectory(outputDir);
                    File.WriteAllText(output, fstText, new UTF8Encoding(false));
                    Console.WriteLine("OK: " + output);
                    return 0;
                }
                bool useFileBase = forceFileBase.HasValue ? forceFileBase.Value : false;
                Parser.CliVars = cliVars;
                Node root = Parser.Parse(file, cliVars, useFileBase, new HashSet<string>(StringComparer.OrdinalIgnoreCase));

                switch (cmd)
                {
                    case "check":
                        Console.WriteLine("OK: " + Path.GetFullPath(file));
                        break;
                    case "json":
                        Console.WriteLine(JsonWriter.Write(root, pretty));
                        break;
                    case "dump":
                        Console.Write(FstWriter.Dump(root));
                        break;
                }
                return 0;
            }
            catch (FstException ex)
            {
                Console.Error.WriteLine("error: " + ex.Message);
                return 1;
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("error: " + ex.Message);
                return 1;
            }
        }

        static Node JsonObjectToNode(string name, IDictionary<string, object> values)
        {
            Node block = new Node(name, Kind.Block);
            foreach (KeyValuePair<string, object> pair in values)
            {
                Node child = JsonValueToNode(pair.Key, pair.Value);
                block.Children.Add(child);
                block.Index[pair.Key] = child;
            }
            return block;
        }

        static Node JsonValueToNode(string name, object value)
        {
            IDictionary<string, object> obj = value as IDictionary<string, object>;
            if (obj != null) return JsonObjectToNode(name, obj);

            ArrayList array = value as ArrayList;
            if (array != null)
            {
                bool allObjects = array.Count > 0;
                bool allScalars = true;
                for (int i = 0; i < array.Count; i++)
                {
                    if (!(array[i] is IDictionary<string, object>)) allObjects = false;
                    if (array[i] is IDictionary<string, object> || array[i] is ArrayList) allScalars = false;
                }
                if (!allObjects && !allScalars && array.Count > 0)
                    throw new FstException("数组不能混合对象、数组和标量: " + name);
                if (allObjects)
                {
                    if (name == "item")
                    {
                        Node items = new Node(name, Kind.ItemList);
                        foreach (object item in array) items.Items.Add(JsonObjectToNode("item", (IDictionary<string, object>)item));
                        return items;
                    }
                    Node entries = new Node(name, Kind.Block);
                    for (int i = 0; i < array.Count; i++)
                    {
                        string entryName = "entry_" + (i + 1).ToString("D6", CultureInfo.InvariantCulture);
                        Node entry = JsonObjectToNode(entryName, (IDictionary<string, object>)array[i]);
                        entries.Children.Add(entry);
                        entries.Index[entryName] = entry;
                    }
                    return entries;
                }
                Node list = new Node(name, Kind.List);
                foreach (object item in array) { list.Values.Add(item); list.RawValues.Add(null); }
                return list;
            }

            Node scalar = new Node(name, Kind.Scalar);
            scalar.Value = value;
            return scalar;
        }

        static void Usage()
        {
            Console.WriteLine("fstc — FST/1.1.2 通用解析器 / 转换器");
            Console.WriteLine();
            Console.WriteLine("用法:");
            Console.WriteLine("  fstc check <file> [--var k=v] [--pathbase exe|file]");
            Console.WriteLine("  fstc json  <file> [--var k=v] [--pathbase exe|file] [--pretty]");
            Console.WriteLine("  fstc dump  <file> [--var k=v] [--pathbase exe|file]");
            Console.WriteLine("  fstc from-json <input.json> <output.fst>");
            Console.WriteLine();
            Console.WriteLine("说明:");
            Console.WriteLine("  check  只校验语法，成功输出 OK");
            Console.WriteLine("  json   输出 JSON（供 PowerShell/Python/JS 使用）");
            Console.WriteLine("  dump   解析后重新序列化为 FST/1.1.2");
            Console.WriteLine("  from-json 将 JSON 对象转换为 FST/1.1.2");
            Console.WriteLine();
            Console.WriteLine("方言要点:");
            Console.WriteLine("  !var name=value        变量；${name} 引用；保留变量 pathbase=exe|file");
            Console.WriteLine("  _:                     匿名映射，子项名即 ID");
            Console.WriteLine("  item:                  对象数组（FST/1 兼容）");
            Console.WriteLine("  重复标量键 -> 数组；映射内重复键 -> 报错");
            Console.WriteLine("  fint: 1f=1000, 2.5f=2500（定点，游戏热路径用；需要精度时用 float）");
            Console.WriteLine("  float: 1.5 / -0.125 / 1.5d（普通小数即 float）");
        }
    }
}
