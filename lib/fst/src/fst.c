#define _GNU_SOURCE
#ifndef FST_BUILD_SHARED
#define FST_BUILD_SHARED
#endif
#include "fst.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <math.h>
#include <stdarg.h>
#include <sys/stat.h>

#ifndef PATH_MAX
#define PATH_MAX 4096
#endif

#ifdef _WIN32
#include <direct.h>
#include <windows.h>
#define strcasecmp _stricmp
#define strtok_r strtok_s
#define FST_MKDIR(p) _mkdir(p)
#define PATH_SEP '\\'
#else
#include <strings.h>
#include <unistd.h>
#define FST_MKDIR(p) mkdir((p), 0777)
#define PATH_SEP '/'
#endif

/* ------------------------------------------------------------------ */
/* 鍩虹绫诲瀷                                                            */
/* ------------------------------------------------------------------ */

typedef enum {
    V_NULL,
    V_BOOL,
    V_INT,
    V_DOUBLE,
    V_STRING
} vtype;

typedef struct {
    vtype type;
    long long i;
    double d;
    int b;
    char *s;
    char *raw;
} value;

struct fst_node {
    char *name;
    fst_node_kind kind;
    value scalar;
    value *values;
    size_t nvalues, cvalues;
    struct fst_node **children;
    size_t nchildren, cchildren;
    struct fst_node **items;
    size_t nitems, citems;
    struct fst_node *parent;
};

struct fst_document {
    struct fst_node *root;
};

typedef struct {
    char *s;
    int indent;
    int line;
} source_line;

typedef struct {
    char *name;
    char *value;
} var;

typedef struct {
    struct fst_node *root;
    source_line *lines;
    size_t n, pos;
    var *vars;
    size_t nv, cv;
    int indent_width;
    int filebase;
    int include_depth;
    unsigned depth, max_depth;
    char *file, *dir;
    fst_error *err;
    int failed;
    unsigned nodes, max_nodes;
    char **stack;
    size_t nstack;
} parser;

typedef struct {
    char *s;
    size_t n, cap;
} buf;

/* ------------------------------------------------------------------ */
/* 閿欒涓庡熀纭€宸ュ叿                                                      */
/* ------------------------------------------------------------------ */

static void seterr(fst_error *e, fst_status c, int line, const char *fmt, ...)
{
    if (!e) return;
    e->code = c;
    e->line = (uint32_t)line;
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(e->message, sizeof(e->message), fmt, ap);
    va_end(ap);
}

static char *xstrndup(const char *s, size_t n)
{
    char *p = (char *)malloc(n + 1);
    if (!p) return NULL;
    memcpy(p, s, n);
    p[n] = 0;
    return p;
}

static char *trim(char *s)
{
    while (isspace((unsigned char)*s)) s++;
    size_t n = strlen(s);
    while (n && isspace((unsigned char)s[n - 1])) s[--n] = 0;
    return s;
}

/* ------------------------------------------------------------------ */
/* 鍔ㄦ€佺紦鍐插尯                                                          */
/* ------------------------------------------------------------------ */

static void bneed(buf *b, size_t x)
{
    if (b->n + x + 1 > b->cap) {
        size_t c = b->cap ? b->cap : 256;
        while (c < b->n + x + 1) c *= 2;
        char *p = realloc(b->s, c);
        if (!p) abort();
        b->s = p;
        b->cap = c;
    }
}

static void bputn(buf *b, const char *s, size_t n)
{
    bneed(b, n);
    memcpy(b->s + b->n, s, n);
    b->n += n;
    b->s[b->n] = 0;
}

static void bputs(buf *b, const char *s)
{
    bputn(b, s, strlen(s));
}

static void bprintf(buf *b, const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    va_list cp;
    va_copy(cp, ap);
    int n = vsnprintf(NULL, 0, fmt, cp);
    va_end(cp);
    if (n > 0) {
        bneed(b, (size_t)n);
        vsnprintf(b->s + b->n, (size_t)n + 1, fmt, ap);
        b->n += (size_t)n;
    }
    va_end(ap);
}

/* ------------------------------------------------------------------ */
/* 鑺傜偣绠＄悊                                                            */
/* ------------------------------------------------------------------ */

static struct fst_node *node_new(
    parser *p, const char *name, fst_node_kind k,
    struct fst_node *parent, int line)
{
    if (p && ++p->nodes > p->max_nodes) {
        seterr(p->err, FST_E_LIMIT, line, "FST node limit exceeded");
        p->failed = 1;
        return NULL;
    }

    struct fst_node *n = calloc(1, sizeof(*n));
    if (!n) {
        if (p) {
            seterr(p->err, FST_E_NOMEM, line, "out of memory");
            p->failed = 1;
        }
        return NULL;
    }

    n->name = strdup(name ? name : "");
    n->kind = k;
    n->parent = parent;
    return n;
}

static void addchild(struct fst_node *p, struct fst_node *n)
{
    if (p->nchildren == p->cchildren) {
        p->cchildren = p->cchildren ? p->cchildren * 2 : 8;
        p->children = realloc(p->children, p->cchildren * sizeof(*p->children));
    }
    p->children[p->nchildren++] = n;
}

static void additem(struct fst_node *p, struct fst_node *n)
{
    if (p->nitems == p->citems) {
        p->citems = p->citems ? p->citems * 2 : 4;
        p->items = realloc(p->items, p->citems * sizeof(*p->items));
    }
    p->items[p->nitems++] = n;
}

static void addvalue(struct fst_node *n, value v)
{
    if (n->nvalues == n->cvalues) {
        n->cvalues = n->cvalues ? n->cvalues * 2 : 4;
        n->values = realloc(n->values, n->cvalues * sizeof(value));
    }
    n->values[n->nvalues++] = v;
}

static struct fst_node *findnode(struct fst_node *n, const char *k)
{
    for (size_t i = 0; i < n->nchildren; i++)
        if (!strcmp(n->children[i]->name, k))
            return n->children[i];
    return NULL;
}

/* ------------------------------------------------------------------ */
/* 瀛楃涓叉壂鎻忚緟鍔?                                                     */
/* ------------------------------------------------------------------ */

static int topchar(const char *s, char target)
{
    char q = 0;
    for (int i = 0; s[i]; i++) {
        if (q) {
            if (s[i] == '\\' && s[i + 1]) { i++; continue; }
            if (s[i] == q) q = 0;
            continue;
        }
        if (s[i] == '\'' || s[i] == '"') { q = s[i]; continue; }
        if (s[i] == target) return i;
    }
    return -1;
}

static int topcolon(const char *s)
{
    char q = 0;
    for (int i = 0; s[i]; i++) {
        if (q) {
            if (s[i] == '\\' && s[i + 1]) { i++; continue; }
            if (s[i] == q) q = 0;
            continue;
        }
        if (s[i] == '\'' || s[i] == '"') { q = s[i]; continue; }
        if (s[i] == '=') return -1;
        if (s[i] == ':') return i;
    }
    return -1;
}

static char *unescape(const char *s);

static char *unquote(const char *s)
{
    char *t = strdup(s);
    t = trim(t);
    size_t n = strlen(t);

    if (n >= 2 &&
        ((t[0] == '"' && t[n - 1] == '"') ||
         (t[0] == '\'' && t[n - 1] == '\''))) {
        char *inner = xstrndup(t + 1, n - 2);
        char *r = unescape(inner);
        free(inner);
        free(t);
        return r;
    }
    return t;
}

static char *unescape(const char *s)
{
    buf b = {0};
    for (size_t i = 0; s[i]; i++) {
        if (s[i] == '\\' && s[i + 1] &&
            (s[i + 1] == '\\' || s[i + 1] == '\'' ||
             s[i + 1] == '"' || s[i + 1] == '$')) {
            i++;
            bputn(&b, s + i, 1);
        } else {
            bputn(&b, s + i, 1);
        }
    }
    return b.s ? b.s : strdup("");
}

static int split_tokens(const char *s, char ***out)
{
    char **a = NULL;
    int n = 0;
    buf b = {0};
    char q = 0;

    for (size_t i = 0;; i++) {
        char c = s[i];

        if (q) {
            if (!c) break;
            bputn(&b, &c, 1);
            if (c == '\\' && s[i + 1]) {
                i++;
                bputn(&b, s + i, 1);
                continue;
            }
            if (c == q) q = 0;
            continue;
        }

        if (c == '\'' || c == '"') {
            q = c;
            bputn(&b, &c, 1);
            continue;
        }

        if (!c || isspace((unsigned char)c)) {
            if (b.n) {
                a = realloc(a, (n + 1) * sizeof(char *));
                a[n++] = b.s;
                b = (buf){0};
            }
            if (!c) break;
            continue;
        }

        bputn(&b, &c, 1);
    }

    *out = a;
    return n;
}

/* ------------------------------------------------------------------ */
/* 鍙橀噺鏇挎崲                                                            */
/* ------------------------------------------------------------------ */

static char *substitute(parser *p, const char *raw, int line)
{
    buf b = {0};

    for (size_t i = 0; raw[i];) {
        if (raw[i] == '\\' && raw[i + 1] == '$' && raw[i + 2] == '{') {
            bputs(&b, "${");
            i += 3;
            continue;
        }

        if (raw[i] == '$' && raw[i + 1] == '{') {
            const char *e = strchr(raw + i + 2, '}');
            if (!e) {
                seterr(p->err, FST_E_SYNTAX, line, "variable reference missing }");
                p->failed = 1;
                break;
            }

            char *k = xstrndup(raw + i + 2, (size_t)(e - (raw + i + 2)));
            const char *v = NULL;
            for (size_t j = 0; j < p->nv; j++)
                if (!strcmp(p->vars[j].name, k)) {
                    v = p->vars[j].value;
                    break;
                }

            if (!v) {
                seterr(p->err, FST_E_SYNTAX, line, "undefined variable: %s", k);
                p->failed = 1;
                free(k);
                break;
            }

            bputs(&b, v);
            free(k);
            i = (size_t)(e - raw) + 1;
            continue;
        }

        bputn(&b, raw + i, 1);
        i++;
    }

    return b.s ? b.s : strdup("");
}

/* ------------------------------------------------------------------ */
/* 鍊兼帹鏂?                                                             */
/* ------------------------------------------------------------------ */

static value infer_value(const char *raw)
{
    value v = {0};
    char *t = strdup(raw);
    t = trim(t);
    size_t n = strlen(t);
    v.raw = strdup(raw);

    /* 瀛楃涓?*/
    if (n >= 2 &&
        ((t[0] == '"' && t[n - 1] == '"') ||
         (t[0] == '\'' && t[n - 1] == '\''))) {
        v.type = V_STRING;
        char *inner = xstrndup(t + 1, n - 2);
        v.s = unescape(inner);
        free(inner);
        free(t);
        return v;
    }

    /* null */
    if (!strcasecmp(t, "null")) {
        v.type = V_NULL;
        free(t);
        return v;
    }

    /* bool */
    if (!strcasecmp(t, "true") || !strcasecmp(t, "yes") || !strcasecmp(t, "on")) {
        v.type = V_BOOL;
        v.b = 1;
        free(t);
        return v;
    }
    if (!strcasecmp(t, "false") || !strcasecmp(t, "no") || !strcasecmp(t, "off")) {
        v.type = V_BOOL;
        v.b = 0;
        free(t);
        return v;
    }

    /* 鏁存暟 */
    char *end = NULL;
    errno = 0;
    long long iv = strtoll(t, &end, 10);
    if (!errno && end && *end == 0 && end != t) {
        v.type = V_INT;
        v.i = iv;
        free(t);
        return v;
    }

    /* fint */
    n = strlen(t);
    if (n >= 2 && t[n - 1] == 'f') {
        t[n - 1] = 0;
        int neg = t[0] == '-';
        char *digits = t + (neg ? 1 : 0);
        char *dot = strchr(digits, '.');

        if (!dot) {
            errno = 0;
            iv = strtoll(digits, &end, 10);
            if (!errno && end && !*end) {
                v.type = V_INT;
                v.i = (neg ? -1 : 1) * iv * 1000;
                free(t);
                return v;
            }
        } else if (strlen(dot + 1) <= 3) {
            char frac[4] = {0};
            strncpy(frac, dot + 1, 3);
            while (strlen(frac) < 3) strcat(frac, "0");
            *dot = 0;

            long long ip = strtoll(digits, NULL, 10);
            long long fp = strtoll(frac, NULL, 10);
            v.type = V_INT;
            v.i = (neg ? -1 : 1) * (llabs(ip) * 1000 + fp);
            free(t);
            return v;
        }
    }

    /* double锛屽吋瀹圭粨灏?d */
    size_t tn = strlen(t);
    char *num = t;
    char *numcopy = NULL;

    if (tn && tolower((unsigned char)t[tn - 1]) == 'd') {
        numcopy = strdup(t);
        numcopy[tn - 1] = 0;
        if (strpbrk(numcopy, ".eE"))
            num = numcopy;
        else {
            free(numcopy);
            numcopy = NULL;
        }
    }

    errno = 0;
    double d = strtod(num, &end);
    if (end && *end == 0 && end != num && strpbrk(num, ".eE")) {
        v.type = V_DOUBLE;
        v.d = d;
        free(numcopy);
        free(t);
        return v;
    }

    free(numcopy);

    /* 鍏朵粬閮芥寜瀛楃涓?*/
    v.type = V_STRING;
    v.s = unescape(t);
    free(t);
    return v;
}

/* ------------------------------------------------------------------ */
/* 鏍囬噺涓庡垪琛ㄦ坊鍔?                                                     */
/* ------------------------------------------------------------------ */

static void addscalar(
    parser *p, struct fst_node *parent,
    const char *name, const char *raw, int line)
{
    /* fint 灏忔暟浣嶆鏌?*/
    char *probe = strdup(raw);
    char *pt = trim(probe);
    size_t pn = strlen(pt);
    if (pn > 1 && pt[pn - 1] == 'f' && strchr(pt, '.') &&
        strlen(strchr(pt, '.') + 1) > 3) {
        seterr(p->err, FST_E_SYNTAX, line,
               "fint decimal precision exceeds 3 places: %s", pt);
        p->failed = 1;
        free(probe);
        return;
    }
    free(probe);

    char *sub = substitute(p, raw, line);
    if (p->failed) {
        free(sub);
        return;
    }

    value v = infer_value(sub);
    struct fst_node *old = findnode(parent, name);

    if (!old) {
        old = node_new(p, name, FST_NODE_SCALAR, parent, line);
        if (!old) {
            free(sub);
            return;
        }
        old->scalar = v;
        addchild(parent, old);
    } else if (parent->kind == FST_NODE_MAP) {
        seterr(p->err, FST_E_SYNTAX, line, "duplicate map key: %s", name);
        p->failed = 1;
    } else if (old->kind == FST_NODE_LIST) {
        addvalue(old, v);
    } else if (old->kind == FST_NODE_SCALAR) {
        value first = old->scalar;
        old->kind = FST_NODE_LIST;
        memset(&old->scalar, 0, sizeof(old->scalar));
        addvalue(old, first);
        addvalue(old, v);
    } else {
        seterr(p->err, FST_E_SYNTAX, line,
               "key %s already defined as a block", name);
        p->failed = 1;
    }

    free(sub);
}

static void addlist(
    parser *p, struct fst_node *parent,
    const char *name, const char *rest, int line)
{
    char **tok = NULL;
    int n = split_tokens(rest, &tok);

    struct fst_node *old = findnode(parent, name);
    if (!old) {
        old = node_new(p, name, FST_NODE_LIST, parent, line);
        if (!old) return;
        addchild(parent, old);
    } else if (old->kind != FST_NODE_LIST) {
        seterr(p->err, FST_E_SYNTAX, line,
               "key %s already exists and cannot be a list", name);
        p->failed = 1;
        goto done;
    }

    for (int i = 0; i < n; i++) {
        char *s = substitute(p, tok[i], line);
        if (!p->failed) addvalue(old, infer_value(s));
        free(s);
    }

done:
    for (int i = 0; i < n; i++) free(tok[i]);
    free(tok);
}

static struct fst_node *newcontainer(
    parser *p, struct fst_node *parent, const char *name, int line)
{
    if (parent->kind == FST_NODE_MAP) {
        if (findnode(parent, name)) {
            seterr(p->err, FST_E_SYNTAX, line, "duplicate map key: %s", name);
            p->failed = 1;
            return NULL;
        }
        struct fst_node *n = node_new(p, name, FST_NODE_BLOCK, parent, line);
        addchild(parent, n);
        return n;
    }

    if (!strcmp(name, "item")) {
        struct fst_node *l = findnode(parent, "item");
        if (!l) {
            l = node_new(p, "item", FST_NODE_ITEM_LIST, parent, line);
            addchild(parent, l);
        }
        if (l->kind != FST_NODE_ITEM_LIST) {
            seterr(p->err, FST_E_SYNTAX, line, "item already defined as non-list");
            p->failed = 1;
            return NULL;
        }
        struct fst_node *it = node_new(p, "item", FST_NODE_BLOCK, l, line);
        additem(l, it);
        return it;
    }

    if (!strcmp(name, "_")) {
        struct fst_node *m = findnode(parent, "__map__");
        if (!m) {
            m = node_new(p, "__map__", FST_NODE_MAP, parent, line);
            addchild(parent, m);
        }
        return m;
    }

    if (findnode(parent, name)) {
        seterr(p->err, FST_E_SYNTAX, line, "duplicate block: %s", name);
        p->failed = 1;
        return NULL;
    }

    struct fst_node *n = node_new(p, name, FST_NODE_BLOCK, parent, line);
    addchild(parent, n);
    return n;
}

/* ------------------------------------------------------------------ */
/* 瑙ｆ瀽                                                                */
/* ------------------------------------------------------------------ */

static int parse_children(parser *p, struct fst_node *parent, int parent_indent);

static void parse_kv(parser *p, struct fst_node *parent, const char *text, int line)
{
    const char *s = text;

    while (*s && !p->failed) {
        while (isspace((unsigned char)*s)) s++;
        if (!*s) break;

        /* 璇诲彇閿悕銆傚厑璁稿甫寮曞彿鐨勯敭鍚嶅寘鍚┖鏍笺€?*/
        const char *key_start = s;
        const char *key_end = NULL;

        if (*s == '\'' || *s == '"') {
            char q = *s++;
            while (*s) {
                if (*s == '\\' && s[1]) {
                    s += 2;
                    continue;
                }
                if (*s++ == q) break;
            }
            if (s == key_start + 1 || s[-1] != q) {
                seterr(p->err, FST_E_SYNTAX, line,
                       "unterminated quoted key");
                p->failed = 1;
                break;
            }
            key_end = s;
        } else {
            while (*s && !isspace((unsigned char)*s) && *s != '=') s++;
            key_end = s;
        }

        while (isspace((unsigned char)*s)) s++;
        if (*s != '=') {
            char *token = xstrndup(key_start, (size_t)(key_end - key_start));
            seterr(p->err, FST_E_SYNTAX, line,
                   "expected '=' after key: %s", token);
            free(token);
            p->failed = 1;
            break;
        }

        char *key_raw = xstrndup(key_start, (size_t)(key_end - key_start));
        char *key = unquote(trim(key_raw));
        free(key_raw);
        if (!*key) {
            seterr(p->err, FST_E_SYNTAX, line, "empty key before '='");
            free(key);
            p->failed = 1;
            break;
        }

        s++; /* '=' */
        while (isspace((unsigned char)*s)) s++;
        if (!*s) {
            seterr(p->err, FST_E_SYNTAX, line,
                   "missing value for key: %s", key);
            free(key);
            p->failed = 1;
            break;
        }

        /* 寮曞彿鍊煎彲鍖呭惈绌烘牸锛涢潪寮曞彿鍊煎欢缁師鏈夌殑鍗?token 瑙勫垯銆?*/
        const char *value_start = s;
        const char *value_end = NULL;
        if (*s == '\'' || *s == '"') {
            char q = *s++;
            int closed = 0;
            while (*s) {
                if (*s == '\\' && s[1]) {
                    s += 2;
                    continue;
                }
                if (*s++ == q) {
                    closed = 1;
                    break;
                }
            }
            if (!closed) {
                seterr(p->err, FST_E_SYNTAX, line,
                       "unterminated quoted value for key: %s", key);
                free(key);
                p->failed = 1;
                break;
            }
            value_end = s;
            if (*s && !isspace((unsigned char)*s)) {
                seterr(p->err, FST_E_SYNTAX, line,
                       "unexpected character after quoted value for key: %s", key);
                free(key);
                p->failed = 1;
                break;
            }
        } else {
            while (*s && !isspace((unsigned char)*s)) s++;
            value_end = s;
        }

        char *value = xstrndup(value_start, (size_t)(value_end - value_start));
        addscalar(p, parent, key, value, line);
        free(value);
        free(key);
    }
}

static void parse_inline(parser *p, struct fst_node *parent, const char *text, int line)
{
    int c = topcolon(text);
    if (c > 0 && topchar(text + c + 1, '=') > 0) {
        char *k = xstrndup(text, (size_t)c);
        char *key = unquote(trim(k));
        struct fst_node *n = newcontainer(p, parent, key, line);
        free(key);
        free(k);
        if (n) parse_kv(p, n, trim((char *)text + c + 1), line);
        return;
    }
    parse_kv(p, parent, text, line);
}

static void parse_statement(parser *p, struct fst_node *parent, source_line *l)
{
    char *text = strdup(l->s);
    int c = topcolon(text);
    int block = (c > 0 && (size_t)c == strlen(text) - 1);

    if (block) {
        text[c] = 0;
        char *key = unquote(trim(text));
        struct fst_node *n = newcontainer(p, parent, key, l->line);
        free(key);
        if (n) parse_children(p, n, l->indent);
        free(text);
        return;
    }

    if (c > 0) {
        text[c] = 0;
        char *name = unquote(trim(text));
        char *rest = trim(l->s + c + 1);

        if (*rest) {
            if (!strcmp(rest, "[]")) {
                addlist(p, parent, name, "", l->line);
            } else if (parent->kind == FST_NODE_MAP && topchar(rest, '=') < 0) {
                addscalar(p, parent, name, rest, l->line);
            } else if (topchar(rest, '=') > 0) {
                struct fst_node *n = newcontainer(p, parent, name, l->line);
                if (n) parse_inline(p, n, rest, l->line);
            } else {
                addlist(p, parent, name, rest, l->line);
            }

            free(name);
            free(text);

            if (p->pos < p->n && p->lines[p->pos].indent > l->indent) {
                seterr(p->err, FST_E_SYNTAX, l->line,
                       "previous line is not a block but next line is indented");
                p->failed = 1;
            }
            return;
        }
    }

    parse_kv(p, parent, l->s, l->line);
    free(text);

    if (p->pos < p->n && p->lines[p->pos].indent > l->indent) {
        seterr(p->err, FST_E_SYNTAX, l->line,
               "previous line is not a block but next line is indented");
        p->failed = 1;
    }
}

static int parse_children(parser *p, struct fst_node *parent, int parent_indent)
{
    if (p->pos >= p->n) return 1;
    int level = p->lines[p->pos].indent;
    if (level <= parent_indent) return 1;

    if (++p->depth > p->max_depth) {
        seterr(p->err, FST_E_LIMIT, p->lines[p->pos].line,
               "maximum nesting depth exceeded");
        p->failed = 1;
        p->depth--;
        return 0;
    }

    while (p->pos < p->n && p->lines[p->pos].indent == level && !p->failed) {
        source_line *l = &p->lines[p->pos++];
        size_t before = p->pos;
        parse_statement(p, parent, l);

        if (p->pos == before &&
            p->pos < p->n &&
            p->lines[p->pos].indent > l->indent) {
            seterr(p->err, FST_E_SYNTAX, l->line, "unexpected indentation");
            p->failed = 1;
        }
    }

    p->depth--;
    return !p->failed;
}

/* ------------------------------------------------------------------ */
/* 鍙橀噺琛ㄤ笌璺緞                                                        */
/* ------------------------------------------------------------------ */

static int addvar(parser *p, const char *k, const char *v)
{
    for (size_t i = 0; i < p->nv; i++) {
        if (!strcmp(p->vars[i].name, k)) {
            free(p->vars[i].value);
            p->vars[i].value = strdup(v);
            return 1;
        }
    }

    if (p->nv == p->cv) {
        p->cv = p->cv ? p->cv * 2 : 8;
        p->vars = realloc(p->vars, p->cv * sizeof(var));
    }

    p->vars[p->nv++] = (var){strdup(k), strdup(v)};
    return 1;
}

static char *dirname_dup(const char *path)
{
    char *t = strdup(path);
    char *p = strrchr(t, '/');
    char *q = strrchr(t, '\\');
    if (q && (!p || q > p)) p = q;

    if (!p) {
        strcpy(t, ".");
    } else if (p == t) {
        t[1] = 0;
    } else if (p == t + 2 && t[1] == ':') {
        p[1] = PATH_SEP;
        p[2] = 0;
    } else {
        *p = 0;
    }
    return t;
}

static char *fullpath(const char *path, const char *base)
{
    char tmp[PATH_MAX];
    if (path[0] == '/' ||
        (isalpha((unsigned char)path[0]) && path[1] == ':')) {
        snprintf(tmp, sizeof(tmp), "%s", path);
    } else {
        snprintf(tmp, sizeof(tmp), "%s/%s", base ? base : ".", path);
    }

#ifdef _WIN32
    char out[PATH_MAX];
    if (_fullpath(out, tmp, sizeof(out))) return strdup(out);
#else
    char out[PATH_MAX];
    if (realpath(tmp, out)) return strdup(out);
#endif
    return strdup(tmp);
}

static char *strip_comment(const char *s)
{
    char q = 0;
    buf b = {0};

    for (size_t i = 0; s[i]; i++) {
        char c = s[i];

        if (q) {
            bputn(&b, &c, 1);
            if (c == '\\' && s[i + 1]) {
                bputn(&b, s + i + 1, 1);
                i++;
                continue;
            }
            if (c == q) q = 0;
            continue;
        }

        if (c == '\'' || c == '"') {
            q = c;
            bputn(&b, &c, 1);
            continue;
        }

        if (c == '#' && (i == 0 || isspace((unsigned char)s[i - 1]))) break;
        if (c == '/' && s[i + 1] == '/' &&
            (i == 0 || isspace((unsigned char)s[i - 1]))) break;

        bputn(&b, &c, 1);
    }

    return b.s ? b.s : strdup("");
}

/* ------------------------------------------------------------------ */
/* Include 鍚堝苟                                                        */
/* ------------------------------------------------------------------ */

static void node_free(struct fst_node *n);
static void parser_cleanup(parser *p);

static void merge_defaults(struct fst_node *target, struct fst_node *source)
{
    for (size_t i = 0; i < source->nchildren; i++) {
        struct fst_node *s = source->children[i];
        struct fst_node *t = findnode(target, s->name);

        if (!t) {
            addchild(target, s);
            s->parent = target;
            source->children[i] = NULL;
            continue;
        }

        if ((t->kind == FST_NODE_BLOCK || t->kind == FST_NODE_MAP) &&
            t->kind == s->kind) {
            merge_defaults(t, s);
        } else if (t->kind == FST_NODE_ITEM_LIST &&
                   s->kind == FST_NODE_ITEM_LIST) {
            if (s->nitems) {
                struct fst_node **a =
                    malloc((t->nitems + s->nitems) * sizeof(*a));
                memcpy(a, s->items, s->nitems * sizeof(*a));
                memcpy(a + s->nitems, t->items, t->nitems * sizeof(*a));
                free(t->items);
                t->items = a;
                t->nitems += s->nitems;
                t->citems = t->nitems;
                free(s->items);
                s->items = NULL;
                s->nitems = s->citems = 0;
            }
        }
    }
}

/* ------------------------------------------------------------------ */
/* 鏂囦欢瑙ｆ瀽                                                            */
/* ------------------------------------------------------------------ */

static int parse_text(
    parser *p, const char *text, const char *path, const fst_options *opts);

static int parse_file_internal(
    parser *p, const char *path, const fst_options *opts)
{
    FILE *f = fopen(path, "rb");
    if (!f) {
        seterr(p->err, FST_E_IO, 0, "cannot open %s: %s", path, strerror(errno));
        return 0;
    }

    fseek(f, 0, SEEK_END);
    long z = ftell(f);
    rewind(f);
    if (z < 0) {
        fclose(f);
        seterr(p->err, FST_E_IO, 0, "cannot size input file: %s", path);
        return 0;
    }

    char *b = malloc((size_t)z + 1);
    if (!b) {
        fclose(f);
        seterr(p->err, FST_E_NOMEM, 0, "out of memory reading %s", path);
        return 0;
    }

    size_t n = fread(b, 1, (size_t)z, f);
    b[n] = 0;
    fclose(f);

    int ok = parse_text(p, b, path, opts);
    free(b);
    return ok;
}

static int parse_text(
    parser *p, const char *text, const char *path, const fst_options *opts)
{
    if (p->include_depth > 64) {
        seterr(p->err, FST_E_INCLUDE, 0,
               "Include depth exceeds 64 (possible cycle)");
        p->failed = 1;
        return 0;
    }

    p->file = strdup(path ? path : "<memory>");
    p->dir = dirname_dup(p->file);
    p->indent_width = 4;
    p->filebase = 0;
    p->max_nodes = opts && opts->max_nodes ? opts->max_nodes : 1000000;
    p->max_depth = opts && opts->max_depth ? opts->max_depth : 256;

    /* ---- 绗竴閬嶏細璇诲彇鎸囦护涓庢簮鐮佽 ---- */
    const char *cursor = text;
    int line_no = 0;

    while (cursor && *cursor) {
        const char *end = strchr(cursor, '\n');
        size_t length = end ? (size_t)(end - cursor) : strlen(cursor);
        char *raw = xstrndup(cursor, length);
        line_no++;
        if (length && raw[length - 1] == '\r') raw[length - 1] = 0;

        char *directive = trim(raw);

        /* FST/ 鐗堟湰澶?*/
        if (*directive && !strncmp(directive, "FST/", 4)) {
            const char *v = directive + 4;
            int valid = *v != 0, digit = 0;
            for (; *v; ++v) {
                if (isdigit((unsigned char)*v)) digit = 1;
                else if (*v == '.' && digit) digit = 0;
                else { valid = 0; break; }
            }
            if (!valid || !digit) {
                seterr(p->err, FST_E_SYNTAX, line_no, "invalid FST version header");
                p->failed = 1;
            }
            free(raw);
            if (!end) break;
            cursor = end + 1;
            continue;
        }

        /* !鎸囦护 */
        if (*directive == '!') {
            if (!strncmp(directive, "!indent", 7)) {
                char *eq = strchr(directive, '=');
                int width = eq ? atoi(eq + 1) : 0;
                if (width < 1 || width > 8) {
                    seterr(p->err, FST_E_SYNTAX, line_no, "!indent must be 1..8");
                    p->failed = 1;
                } else {
                    p->indent_width = width;
                }
            } else if (!strncmp(directive, "!var ", 5)) {
                char *body = directive + 5;
                int eq = topchar(body, '=');
                if (eq <= 0) {
                    seterr(p->err, FST_E_SYNTAX, line_no, "!var needs name=value");
                    p->failed = 1;
                } else {
                    char *key = xstrndup(body, (size_t)eq);
                    char *value_text = unquote(trim(body + eq + 1));
                    addvar(p, trim(key), value_text);
                    free(key);
                    free(value_text);
                }
            }
            free(raw);
            if (!end) break;
            cursor = end + 1;
            continue;
        }

        /* 鏅€氭簮鐮佽 */
        char *clean = strip_comment(raw);
        int indent = 0;
        char *q = clean;
        while (*q == ' ' || *q == '\t') {
            indent += *q == '\t' ? p->indent_width : 1;
            ++q;
        }
        q = trim(q);

        if (*q) {
            p->lines = realloc(p->lines, (p->n + 1) * sizeof(source_line));
            p->lines[p->n++] = (source_line){strdup(q), indent, line_no};
        }

        free(clean);
        free(raw);
        if (!end) break;
        cursor = end + 1;
    }

    /* 鍛戒护琛屽彉閲忎紭鍏堜簬鏂囦欢鍙橀噺 */
    if (opts) {
        for (size_t i = 0; i < opts->variable_count; ++i)
            addvar(p, opts->variables[i].name_utf8,
                   opts->variables[i].value_utf8);
    }

    /* pathbase */
    for (size_t i = 0; i < p->nv; ++i) {
        if (!strcmp(p->vars[i].name, "pathbase")) {
            if (!strcasecmp(p->vars[i].value, "file")) p->filebase = 1;
            else if (!strcasecmp(p->vars[i].value, "exe")) p->filebase = 0;
            else {
                seterr(p->err, FST_E_SYNTAX, 0,
                       "pathbase must be exe or file: %s", p->vars[i].value);
                p->failed = 1;
            }
        }
    }

    /* ---- 绗簩閬嶏細瑙ｆ瀽鏍?---- */
    struct fst_node *root = node_new(p, "", FST_NODE_BLOCK, NULL, 0);
    p->root = root;
    p->pos = 0;
    if (!root || p->failed) return 0;

    /* 鏍瑰彲浠ヤ粠浠绘剰缂╄繘灞傚紑濮嬶紝涓?C# parser 淇濇寔涓€鑷?*/
    if (p->n) {
        int top = p->lines[0].indent;
        while (p->pos < p->n &&
               p->lines[p->pos].indent == top &&
               !p->failed) {
            source_line *line = &p->lines[p->pos++];
            parse_statement(p, root, line);
        }

        if (p->pos < p->n && !p->failed) {
            seterr(p->err, FST_E_SYNTAX, p->lines[p->pos].line,
                   "inconsistent indentation");
            p->failed = 1;
        }
    }

    if (p->failed) return 0;

    /* Include锛氳鍖呭惈鏂囦欢鎻愪緵榛樿鍊硷紝褰撳墠鏂囦欢瑕嗙洊 */
    struct fst_node *include = findnode(root, "Include");
    if (include) {
        size_t count =
            include->kind == FST_NODE_LIST ? include->nvalues :
            include->kind == FST_NODE_SCALAR ? 1 : 0;

        for (size_t i = 0; i < count; ++i) {
            value *v = include->kind == FST_NODE_SCALAR
                         ? &include->scalar
                         : &include->values[i];
            if (v->type != V_STRING) continue;

            char *base =
                p->filebase ? strdup(p->dir) :
                (opts && opts->base_path_utf8 ? strdup(opts->base_path_utf8)
                                              : strdup("."));
            char *full = fullpath(v->s, base);
            free(base);

            parser sub = {0};
            sub.err = p->err;
            sub.max_nodes = p->max_nodes;
            sub.max_depth = p->max_depth;
            sub.indent_width = 4;
            sub.include_depth = p->include_depth + 1;

            for (size_t j = 0; j < p->nv; ++j)
                addvar(&sub, p->vars[j].name, p->vars[j].value);

            if (!parse_file_internal(&sub, full, opts)) {
                p->failed = 1;
                free(full);
                node_free(sub.root);
                parser_cleanup(&sub);
                return 0;
            }

            merge_defaults(root, sub.root);
            node_free(sub.root);
            sub.root = NULL;
            parser_cleanup(&sub);
            free(full);
        }

        /* 浠庢牴涓Щ闄?Include 鑺傜偣 */
        for (size_t i = 0; i < root->nchildren; ++i) {
            if (root->children[i] == include) {
                memmove(root->children + i,
                        root->children + i + 1,
                        (root->nchildren - i - 1) * sizeof(*root->children));
                root->nchildren--;
                break;
            }
        }
        node_free(include);
    }

    return 1;
}

/* ------------------------------------------------------------------ */
/* 娓呯悊                                                                */
/* ------------------------------------------------------------------ */

static void node_free(struct fst_node *n)
{
    if (!n) return;

    for (size_t i = 0; i < n->nchildren; i++) node_free(n->children[i]);
    for (size_t i = 0; i < n->nitems; i++) node_free(n->items[i]);

    for (size_t i = 0; i < n->nvalues; i++) {
        free(n->values[i].s);
        free(n->values[i].raw);
    }

    free(n->scalar.s);
    free(n->scalar.raw);
    free(n->values);
    free(n->children);
    free(n->items);
    free(n->name);
    free(n);
}

static void parser_cleanup(parser *p)
{
    for (size_t i = 0; i < p->n; i++) free(p->lines[i].s);
    free(p->lines);

    for (size_t i = 0; i < p->nv; i++) {
        free(p->vars[i].name);
        free(p->vars[i].value);
    }
    free(p->vars);
    free(p->file);
    free(p->dir);
}

static int parse_init(parser *p, const fst_options *o, fst_error *e)
{
    memset(p, 0, sizeof(*p));
    p->err = e;
    p->max_nodes = o && o->max_nodes ? o->max_nodes : 1000000;
    p->max_depth = o && o->max_depth ? o->max_depth : 256;
    p->indent_width = 4;

    if (o) {
        for (size_t i = 0; i < o->variable_count; i++)
            addvar(p, o->variables[i].name_utf8, o->variables[i].value_utf8);
    }
    return 1;
}

/* ------------------------------------------------------------------ */
/* 鍏叡瑙ｆ瀽 API                                                        */
/* ------------------------------------------------------------------ */

uint32_t fst_abi_version(void)
{
    return 0x00010000u;
}

fst_status fst_parse_memory(
    const char *text, size_t len, const fst_options *o,
    fst_document **out, fst_error *e)
{
    if (!text || !out) {
        seterr(e, FST_E_INVALID_ARGUMENT, 0, "null input/output");
        return FST_E_INVALID_ARGUMENT;
    }

    *out = NULL;
    if (e) memset(e, 0, sizeof(*e));

    parser p;
    parse_init(&p, o, e);

    char *t = xstrndup(text, len);
    int ok = parse_text(&p, t, "<memory>", o);
    free(t);

    if (!ok || p.failed) {
        if (p.root) node_free(p.root);
        parser_cleanup(&p);
        return e && e->code ? e->code : FST_E_SYNTAX;
    }

    fst_document *d = calloc(1, sizeof(*d));
    d->root = p.root;
    p.root = NULL;
    parser_cleanup(&p);
    *out = d;
    return FST_OK;
}

fst_status fst_parse_file(
    const char *path, const fst_options *o,
    fst_document **out, fst_error *e)
{
    if (!path || !out) {
        seterr(e, FST_E_INVALID_ARGUMENT, 0, "null path/output");
        return FST_E_INVALID_ARGUMENT;
    }

    *out = NULL;
    if (e) memset(e, 0, sizeof(*e));

    parser p;
    parse_init(&p, o, e);

    char *full = fullpath(path, ".");
    int ok = parse_file_internal(&p, full, o);
    free(full);

    if (!ok || p.failed) {
        if (p.root) node_free(p.root);
        parser_cleanup(&p);
        return e && e->code ? e->code : FST_E_SYNTAX;
    }

    fst_document *d = calloc(1, sizeof(*d));
    d->root = p.root;
    p.root = NULL;
    parser_cleanup(&p);
    *out = d;
    return FST_OK;
}

const fst_node *fst_root(const fst_document *d)
{
    return d ? d->root : NULL;
}

void fst_document_free(fst_document *d)
{
    if (d) {
        node_free(d->root);
        free(d);
    }
}

fst_node_kind fst_node_get_kind(const fst_node *n)
{
    return n ? n->kind : FST_NODE_SCALAR;
}

const char *fst_node_name(const fst_node *n, size_t *l)
{
    if (l) *l = n ? strlen(n->name) : 0;
    return n ? n->name : NULL;
}

const char *fst_node_scalar(const fst_node *n, size_t *l)
{
    const char *s =
        n && n->kind == FST_NODE_SCALAR
            ? (n->scalar.type == V_STRING ? n->scalar.s : n->scalar.raw)
            : NULL;
    if (l) *l = s ? strlen(s) : 0;
    return s;
}

size_t fst_node_child_count(const fst_node *n)
{
    return n ? n->nchildren : 0;
}

const fst_node *fst_node_child_at(const fst_node *n, size_t i)
{
    return n && i < n->nchildren ? n->children[i] : NULL;
}

const fst_node *fst_node_find(const fst_node *n, const char *k)
{
    return n ? findnode((struct fst_node *)n, k) : NULL;
}

size_t fst_node_list_count(const fst_node *n)
{
    return n && n->kind == FST_NODE_LIST ? n->nvalues : 0;
}

const char *fst_node_list_value_at(const fst_node *n, size_t i, size_t *l)
{
    const char *s =
        n && i < n->nvalues
            ? (n->values[i].type == V_STRING ? n->values[i].s : n->values[i].raw)
            : NULL;
    if (l) *l = s ? strlen(s) : 0;
    return s;
}

size_t fst_node_item_count(const fst_node *n)
{
    return n && n->kind == FST_NODE_ITEM_LIST ? n->nitems : 0;
}

const fst_node *fst_node_item_at(const fst_node *n, size_t i)
{
    return n && i < n->nitems ? n->items[i] : NULL;
}

/* ------------------------------------------------------------------ */
/* JSON 杈撳嚭                                                           */
/* ------------------------------------------------------------------ */

static void json_string(buf *b, const char *s)
{
    bputn(b, "\"", 1);
    for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
        char x[8];
        switch (*p) {
            case '"': bputs(b, "\\\""); break;
            case '\\': bputs(b, "\\\\"); break;
            case '\n': bputs(b, "\\n"); break;
            case '\r': bputs(b, "\\r"); break;
            case '\t': bputs(b, "\\t"); break;
            default:
                if (*p < 32) {
                    snprintf(x, sizeof(x), "\\u%04x", *p);
                    bputs(b, x);
                } else {
                    bputn(b, (const char *)p, 1);
                }
        }
    }
    bputn(b, "\"", 1);
}

static void json_value(buf *b, const value *v)
{
    switch (v->type) {
        case V_NULL: bputs(b, "null"); break;
        case V_BOOL: bputs(b, v->b ? "true" : "false"); break;
        case V_INT: bprintf(b, "%lld", v->i); break;
        case V_DOUBLE: bprintf(b, "%.17g", v->d); break;
        default: json_string(b, v->s ? v->s : "");
    }
}

static void json_node(buf *b, const struct fst_node *n, int pretty, int depth);

static void json_obj(buf *b, const struct fst_node *n, int pretty, int depth)
{
    bputn(b, "{", 1);
    int first = 1;

    for (size_t i = 0; i < n->nchildren; i++) {
        const struct fst_node *c = n->children[i];

        /* 鍖垮悕鏄犲皠 __map__ 鎶婂唴瀹瑰钩閾哄埌褰撳墠瀵硅薄 */
        if (c->kind == FST_NODE_MAP) {
            for (size_t j = 0; j < c->nchildren; j++) {
                const struct fst_node *x = c->children[j];
                if (!first) bputn(b, ",", 1);
                first = 0;
                if (pretty) {
                    bputn(b, "\n", 1);
                    for (int k = 0; k < depth + 1; k++) bputs(b, "  ");
                }
                json_string(b, x->name);
                bputs(b, pretty ? ": " : ":");
                json_node(b, x, pretty, depth + 1);
            }
            continue;
        }

        if (!first) bputn(b, ",", 1);
        first = 0;
        if (pretty) {
            bputn(b, "\n", 1);
            for (int k = 0; k < depth + 1; k++) bputs(b, "  ");
        }
        json_string(b, c->name);
        bputs(b, pretty ? ": " : ":");
        json_node(b, c, pretty, depth + 1);
    }

    if (!first && pretty) {
        bputn(b, "\n", 1);
        for (int k = 0; k < depth; k++) bputs(b, "  ");
    }
    bputn(b, "}", 1);
}

static void json_node(buf *b, const struct fst_node *n, int pretty, int depth)
{
    switch (n->kind) {
        case FST_NODE_SCALAR:
            json_value(b, &n->scalar);
            break;

        case FST_NODE_LIST:
            bputn(b, "[", 1);
            for (size_t i = 0; i < n->nvalues; i++) {
                if (i) bputn(b, ",", 1);
                json_value(b, &n->values[i]);
            }
            bputn(b, "]", 1);
            break;

        case FST_NODE_BLOCK:
        case FST_NODE_MAP:
            json_obj(b, n, pretty, depth);
            break;

        case FST_NODE_ITEM_LIST:
            bputn(b, "[", 1);
            for (size_t i = 0; i < n->nitems; i++) {
                if (i) bputn(b, ",", 1);
                if (pretty) {
                    bputn(b, "\n", 1);
                    for (int k = 0; k < depth + 1; k++) bputs(b, "  ");
                }
                json_obj(b, n->items[i], pretty, depth + 1);
            }
            if (n->nitems && pretty) {
                bputn(b, "\n", 1);
                for (int k = 0; k < depth; k++) bputs(b, "  ");
            }
            bputn(b, "]", 1);
            break;
    }
}

/* ------------------------------------------------------------------ */
/* FST 杈撳嚭                                                            */
/* ------------------------------------------------------------------ */

static int safe_token(const char *s)
{
    if (!*s) return 0;
    for (; *s; s++)
        if (!(isalnum((unsigned char)*s) || strchr("_.:/\\-", *s)))
            return 0;
    return 1;
}

static int numeric_raw(const char *s)
{
    char *e;
    strtod(s, &e);
    return e != s && !*e;
}

static void fst_quote(buf *b, const char *s)
{
    if (!*s) {
        bputs(b, "''");
        return;
    }
    if (numeric_raw(s)) {
        bputs(b, s);
        return;
    }
    if (safe_token(s) &&
        strcasecmp(s, "true") && strcasecmp(s, "false") &&
        strcasecmp(s, "yes") && strcasecmp(s, "no") &&
        strcasecmp(s, "on") && strcasecmp(s, "off")) {
        bputs(b, s);
        return;
    }
    bputn(b, "'", 1);
    for (; *s; s++) {
        if (*s == '\\' || *s == '\'') bputn(b, "\\", 1);
        bputn(b, s, 1);
    }
    bputn(b, "'", 1);
}

static void fst_key(buf *b, const char *s)
{
    int safe = *s != 0;
    for (const char *p = s; *p; p++)
        if (!(isalnum((unsigned char)*p) || strchr("_.-", *p)))
            safe = 0;

    if (safe) {
        bputs(b, s);
        return;
    }

    bputn(b, "'", 1);
    for (; *s; s++) {
        if (*s == '\'' || *s == '\\') bputn(b, "\\", 1);
        bputn(b, s, 1);
    }
    bputn(b, "'", 1);
}

static void fst_scalar(buf *b, const value *v)
{
    if (v->type == V_NULL) {
        bputs(b, "null");
    } else if (v->type == V_BOOL) {
        bputs(b, v->b ? "true" : "false");
    } else if (v->type == V_INT) {
        if (v->raw && strchr(v->raw, 'f'))
            bputs(b, trim(v->raw));
        else
            bprintf(b, "%lld", v->i);
    } else if (v->type == V_DOUBLE) {
        if (v->raw && strpbrk(v->raw, ".eE"))
            bputs(b, trim(v->raw));
        else
            bprintf(b, "%.17g", v->d);
    } else {
        fst_quote(b, v->s ? v->s : "");
    }
}

static void fst_children(buf *b, const struct fst_node *n, int depth)
{
    for (size_t i = 0; i < n->nchildren; i++) {
        const struct fst_node *c = n->children[i];

        /* 鍖垮悕鏄犲皠 */
        if (c->kind == FST_NODE_MAP) {
            for (int j = 0; j < depth * 4; j++) bputn(b, " ", 1);
            bputs(b, "_:\n");
            fst_children(b, c, depth + 1);
            continue;
        }

        /* item 鏁扮粍 */
        if (c->kind == FST_NODE_ITEM_LIST) {
            for (size_t k = 0; k < c->nitems; k++) {
                for (int j = 0; j < depth * 4; j++) bputn(b, " ", 1);
                bputs(b, "item:\n");
                fst_children(b, c->items[k], depth + 1);
            }
            continue;
        }

        for (int j = 0; j < depth * 4; j++) bputn(b, " ", 1);

        if (c->kind == FST_NODE_SCALAR) {
            fst_key(b, c->name);
            bputn(b, "=", 1);
            fst_scalar(b, &c->scalar);
            bputn(b, "\n", 1);
        } else if (c->kind == FST_NODE_LIST) {
            fst_key(b, c->name);
            bputn(b, ":", 1);
            if (!c->nvalues) bputs(b, " []");
            for (size_t k = 0; k < c->nvalues; k++) {
                bputn(b, " ", 1);
                fst_scalar(b, &c->values[k]);
            }
            bputn(b, "\n", 1);
        } else if (c->kind == FST_NODE_BLOCK) {
            fst_key(b, c->name);
            bputs(b, ":\n");
            fst_children(b, c, depth + 1);
        }
    }
}

static fst_status write_json_mode(
    const fst_document *d, char **out, size_t *len, int pretty)
{
    if (!d || !out) return FST_E_INVALID_ARGUMENT;
    buf b = {0};
    json_obj(&b, d->root, pretty, 0);
    *out = b.s;
    if (len) *len = b.n;
    return FST_OK;
}

fst_status fst_write_json(
    const fst_document *d, char **out, size_t *len, fst_error *e)
{
    fst_status s = write_json_mode(d, out, len, 1);
    if (e) memset(e, 0, sizeof(*e));
    return s;
}

fst_status fst_write_fst(
    const fst_document *d, char **out, size_t *len, fst_error *e)
{
    if (!d || !out) return FST_E_INVALID_ARGUMENT;

    buf b = {0};
    bputs(&b, "FST/1.1.2\n\n");
    fst_children(&b, d->root, 0);
    *out = b.s;
    if (len) *len = b.n;
    if (e) memset(e, 0, sizeof(*e));
    return FST_OK;
}

void fst_buffer_free(void *p)
{
    free(p);
}

/* ------------------------------------------------------------------ */
/* 鍏煎鏃?C# NativeAOT 鐨勫瓧绗︿覆鎺ュ彛                                    */
/* ------------------------------------------------------------------ */

static char *legacy_result(fst_status st, fst_error *e, char *payload)
{
    if (st == FST_OK) return payload ? payload : strdup("");
    buf b = {0};
    bputs(&b, "ERROR:");
    bputs(&b, e && e->message[0] ? e->message : "FST operation failed");
    return b.s;
}

char *fstc_check(const char *path)
{
    fst_document *d = NULL;
    fst_error e = {0};
    fst_status s = fst_parse_file(path, NULL, &d, &e);
    if (s != FST_OK) return legacy_result(s, &e, NULL);

    char *r = malloc(strlen(path) + 8);
    sprintf(r, "OK: %s", path);
    fst_document_free(d);
    return r;
}

char *fstc_json(const char *path, int pretty)
{
    fst_document *d = NULL;
    fst_error e = {0};
    fst_status s = fst_parse_file(path, NULL, &d, &e);
    if (s != FST_OK) return legacy_result(s, &e, NULL);

    char *r = NULL;
    size_t n;
    write_json_mode(d, &r, &n, pretty);
    fst_document_free(d);
    return r;
}

char *fstc_dump(const char *path)
{
    fst_document *d = NULL;
    fst_error e = {0};
    fst_status s = fst_parse_file(path, NULL, &d, &e);
    if (s != FST_OK) return legacy_result(s, &e, NULL);

    char *r = NULL;
    size_t n;
    fst_write_fst(d, &r, &n, &e);
    fst_document_free(d);
    return r;
}

/* ------------------------------------------------------------------ */
/* 鐩綍鍒涘缓                                                            */
/* ------------------------------------------------------------------ */

static int ensure_parent_dirs(const char *file)
{
    char *dir = dirname_dup(file);
    size_t n = strlen(dir);

    if (n == 2 && isalpha((unsigned char)dir[0]) && dir[1] == ':') {
        free(dir);
        return 1;
    }

    size_t start =
        (n >= 3 && isalpha((unsigned char)dir[0]) && dir[1] == ':') ? 3 :
        (dir[0] == '/' || dir[0] == '\\') ? 1 : 0;

    for (size_t i = start; i <= n; ++i) {
        if (dir[i] == '/' || dir[i] == '\\' || dir[i] == 0) {
            char saved = dir[i];
            dir[i] = 0;
            if (*dir && FST_MKDIR(dir) != 0 && errno != EEXIST) {
                free(dir);
                return 0;
            }
            dir[i] = saved;
        }
    }

    free(dir);
    return 1;
}

/* ------------------------------------------------------------------ */
/* JSON 瑙ｆ瀽锛堢敤浜?from-json锛?                                         */
/* ------------------------------------------------------------------ */

typedef struct {
    const char *s;
    size_t p;
    fst_error *e;
    int bad;
} jp;

static void jws(jp *j)
{
    if (!j || !j->s) return;
    while (isspace((unsigned char)j->s[j->p])) j->p++;
}

static void put_utf8(buf *b, unsigned cp)
{
    if (cp <= 0x7f) {
        char c = (char)cp;
        bputn(b, &c, 1);
    } else if (cp <= 0x7ff) {
        char x[2] = {
            (char)(0xc0 | (cp >> 6)),
            (char)(0x80 | (cp & 63))
        };
        bputn(b, x, 2);
    } else if (cp <= 0xffff) {
        char x[3] = {
            (char)(0xe0 | (cp >> 12)),
            (char)(0x80 | ((cp >> 6) & 63)),
            (char)(0x80 | (cp & 63))
        };
        bputn(b, x, 3);
    } else {
        char x[4] = {
            (char)(0xf0 | (cp >> 18)),
            (char)(0x80 | ((cp >> 12) & 63)),
            (char)(0x80 | ((cp >> 6) & 63)),
            (char)(0x80 | (cp & 63))
        };
        bputn(b, x, 4);
    }
}

static int hex4(const char *s, unsigned *out)
{
    unsigned v = 0;
    for (int i = 0; i < 4; i++) {
        char c = s[i];
        unsigned d;
        if (c >= '0' && c <= '9') d = (unsigned)(c - '0');
        else if (c >= 'a' && c <= 'f') d = (unsigned)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') d = (unsigned)(c - 'A' + 10);
        else return 0;
        v = (v << 4) | d;
    }
    *out = v;
    return 1;
}

static char *jstring(jp *j)
{
    if (j->s[j->p] != '"') return NULL;
    j->p++;

    buf b = {0};
    while (j->s[j->p] && j->s[j->p] != '"') {
        unsigned char c = (unsigned char)j->s[j->p++];

        if (c == '\\') {
            char n = j->s[j->p++];
            switch (n) {
                case 'n': c = '\n'; break;
                case 'r': c = '\r'; break;
                case 't': c = '\t'; break;
                case 'b': c = '\b'; break;
                case 'f': c = '\f'; break;
                case '"':
                case '\\':
                case '/': c = (unsigned char)n; break;

                case 'u': {
                    unsigned cp;
                    if (!hex4(j->s + j->p, &cp)) {
                        j->bad = 1;
                        free(b.s);
                        return NULL;
                    }
                    j->p += 4;

                    /* UTF-16 浠ｇ悊瀵?*/
                    if (cp >= 0xd800 && cp <= 0xdbff &&
                        j->s[j->p] == '\\' && j->s[j->p + 1] == 'u') {
                        unsigned lo;
                        if (hex4(j->s + j->p + 2, &lo) &&
                            lo >= 0xdc00 && lo <= 0xdfff) {
                            cp = 0x10000 + ((cp - 0xd800) << 10) + (lo - 0xdc00);
                            j->p += 6;
                        }
                    }
                    put_utf8(&b, cp);
                    continue;
                }

                default:
                    j->bad = 1;
                    free(b.s);
                    return NULL;
            }
        }

        bputn(&b, (const char *)&c, 1);
    }

    if (j->s[j->p] != '"') {
        j->bad = 1;
        free(b.s);
        return NULL;
    }

    j->p++;
    return b.s ? b.s : strdup("");
}

static struct fst_node *jvalue(
    jp *j, const char *name, struct fst_node *parent);

static struct fst_node *jobject(
    jp *j, const char *name, struct fst_node *parent)
{
    struct fst_node *n = node_new(NULL, name, FST_NODE_BLOCK, parent, 0);
    if (!n) {
        j->bad = 1;
        return NULL;
    }

    j->p++;
    jws(j);

    while (j->s[j->p] && j->s[j->p] != '}') {
        char *k = jstring(j);
        if (!k) {
            j->bad = 1;
            break;
        }

        jws(j);
        if (j->s[j->p++] != ':') {
            free(k);
            j->bad = 1;
            break;
        }

        jws(j);
        struct fst_node *c = jvalue(j, k, n);
        free(k);
        if (!c) break;
        addchild(n, c);

        jws(j);
        if (j->s[j->p] == ',') {
            j->p++;
            jws(j);
            continue;
        }
        if (j->s[j->p] != '}') j->bad = 1;
        break;
    }

    if (j->s[j->p] == '}') j->p++;
    else j->bad = 1;

    return n;
}

static struct fst_node *jvalue(
    jp *j, const char *name, struct fst_node *parent)
{
    jws(j);
    char c = j->s[j->p];

    if (c == '{') return jobject(j, name, parent);

    if (c == '[') {
        j->p++;
        jws(j);

        struct fst_node *n = node_new(NULL, name, FST_NODE_LIST, parent, 0);
        if (!n) {
            j->bad = 1;
            return NULL;
        }

        int objects = 0, scalars = 0;

        while (j->s[j->p] && j->s[j->p] != ']') {
            if (j->s[j->p] == '{') {
                struct fst_node *it = jobject(j, "item", n);
                if (!it) break;
                additem(n, it);
                objects++;
            } else {
                struct fst_node *v = jvalue(j, "", n);
                if (!v) break;
                value x = v->scalar;
                memset(&v->scalar, 0, sizeof(v->scalar));
                addvalue(n, x);
                free(v->name);
                free(v);
                scalars++;
            }

            jws(j);
            if (j->s[j->p] == ',') {
                j->p++;
                jws(j);
                continue;
            }
            if (j->s[j->p] != ']') j->bad = 1;
            break;
        }

        if (j->s[j->p] == ']') j->p++;
        else j->bad = 1;

        if (objects && scalars) j->bad = 1;
        if (objects) n->kind = FST_NODE_ITEM_LIST;
        return n;
    }

    value v = {0};

    if (c == '"') {
        v.type = V_STRING;
        v.s = jstring(j);
    } else if (!strncmp(j->s + j->p, "true", 4)) {
        v.type = V_BOOL;
        v.b = 1;
        j->p += 4;
    } else if (!strncmp(j->s + j->p, "false", 5)) {
        v.type = V_BOOL;
        v.b = 0;
        j->p += 5;
    } else if (!strncmp(j->s + j->p, "null", 4)) {
        v.type = V_NULL;
        j->p += 4;
    } else {
        char *end;
        errno = 0;
        v.d = strtod(j->s + j->p, &end);
        if (end == j->s + j->p || errno) {
            j->bad = 1;
            return NULL;
        }

        size_t z = (size_t)(end - (j->s + j->p));
        char *t = xstrndup(j->s + j->p, z);
        char *ep;
        long long iv = strtoll(t, &ep, 10);

        if (*ep == 0) {
            v.type = V_INT;
            v.i = iv;
        } else {
            v.type = V_DOUBLE;
        }
        v.raw = t;
        j->p += z;
    }

    struct fst_node *n = node_new(NULL, name, FST_NODE_SCALAR, parent, 0);
    if (!n) {
        free(v.s);
        free(v.raw);
        j->bad = 1;
        return NULL;
    }

    n->scalar = v;
    return n;
}

char *fstc_from_json(const char *input, const char *output)
{
    if (!input || !output) return strdup("ERROR: invalid arguments");

    FILE *f = fopen(input, "rb");
    if (!f)
        return legacy_result(FST_E_IO, NULL,
                             strdup("ERROR: cannot open JSON input"));

    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        return strdup("ERROR: cannot seek JSON input");
    }

    long z = ftell(f);
    if (z < 0) {
        fclose(f);
        return strdup("ERROR: cannot size JSON input");
    }

    rewind(f);
    char *s = malloc((size_t)z + 1);
    if (!s) {
        fclose(f);
        return strdup("ERROR: out of memory reading JSON");
    }

    size_t nr = fread(s, 1, (size_t)z, f);
    s[nr] = 0;
    fclose(f);

    jp j = {s, 0, NULL, 0};
    jws(&j);
    struct fst_node *root = jobject(&j, "", NULL);
    jws(&j);

    if (j.bad || j.s[j.p]) {
        node_free(root);
        free(s);
        return strdup("ERROR: invalid JSON or root is not an object");
    }
    free(s);

    fst_document d = {root};
    char *out = NULL;
    size_t len = 0;
    fst_error e = {0};
    fst_write_fst(&d, &out, &len, &e);
    node_free(root);

    if (!ensure_parent_dirs(output)) {
        free(out);
        return strdup("ERROR: cannot create output directory");
    }

    FILE *o = fopen(output, "wb");
    if (!o) {
        free(out);
        return strdup("ERROR: cannot open FST output");
    }

    fwrite(out, 1, len, o);
    fclose(o);
    free(out);

    buf b = {0};
    bputs(&b, "OK: ");
    bputs(&b, output);
    return b.s;
}

void fstc_free(void *p)
{
    free(p);
}

/* ------------------------------------------------------------------ */
/* CLI 鍏ュ彛                                                            */
/* ------------------------------------------------------------------ */

#ifndef FST_NO_MAIN

static void usage(void)
{
    puts(
        "fstc 鈥?FST/1.1.2 C parser\n"
        "Usage:\n"
        "  fstc check <file> [--var k=v] [--pathbase exe|file]\n"
        "  fstc json <file> [--var k=v] [--pathbase exe|file] [--pretty]\n"
        "  fstc dump <file> [--var k=v] [--pathbase exe|file]\n"
        "  fstc from-json <input.json> <output.fst>");
}

int main(int argc, char **argv)
{
    if (argc < 2 || !strcmp(argv[1], "--help") || !strcmp(argv[1], "-h")) {
        usage();
        return 0;
    }

    const char *cmd = argv[1];

    if (!strcmp(cmd, "from-json")) {
        if (argc < 4) {
            usage();
            return 2;
        }
        char *r = fstc_from_json(argv[2], argv[3]);
        if (!strncmp(r, "ERROR:", 6)) {
            fprintf(stderr, "%s\n", r);
            free(r);
            return 1;
        }
        puts(r);
        free(r);
        return 0;
    }

    if (argc < 3) {
        usage();
        return 2;
    }

    const char *path = argv[2];
    int pretty = 0;
    fst_variable *vars = NULL;
    size_t nv = 0;
    int pathbase_file = 0;

    for (int i = 3; i < argc; i++) {
        if (!strcmp(argv[i], "--pretty")) {
            pretty = 1;
            continue;
        }

        if (!strcmp(argv[i], "--pathbase") && i + 1 < argc) {
            const char *v = argv[++i];
            if (!strcmp(v, "file")) pathbase_file = 1;
            else if (!strcmp(v, "exe")) pathbase_file = 0;
            else {
                fprintf(stderr, "error: --pathbase must be exe or file\n");
                free(vars);
                return 2;
            }
            continue;
        }

        if (!strcmp(argv[i], "--var") && i + 1 < argc) {
            const char *kv = argv[++i];
            const char *eq = strchr(kv, '=');
            if (!eq || eq == kv) {
                fprintf(stderr, "error: --var requires k=v\n");
                free(vars);
                return 2;
            }
            vars = realloc(vars, (nv + 1) * sizeof(*vars));
            vars[nv++] = (fst_variable){
                xstrndup(kv, (size_t)(eq - kv)),
                strdup(eq + 1)
            };
            continue;
        }

        fprintf(stderr, "error: unknown option %s\n", argv[i]);
        free(vars);
        return 2;
    }

    char *exe_dir = dirname_dup(argv[0]);

    fst_options options = {0};
    options.struct_size = sizeof(options);
    options.base_path_utf8 = exe_dir;
    options.variables = vars;
    options.variable_count = nv;

    if (pathbase_file) {
        fst_variable *more = realloc(vars, (nv + 1) * sizeof(*vars));
        vars = more;
        vars[nv++] = (fst_variable){strdup("pathbase"), strdup("file")};
        options.variables = vars;
        options.variable_count = nv;
    }

    fst_document *d = NULL;
    fst_error e = {0};
    fst_status st = fst_parse_file(path, &options, &d, &e);

    for (size_t i = 0; i < nv; i++) {
        if (strcmp(vars[i].name_utf8, "pathbase"))
            free((void *)vars[i].name_utf8);
        free((void *)vars[i].value_utf8);
    }
    free(vars);
    free(exe_dir);

    if (st != FST_OK) {
        fprintf(stderr, "error: %s\n", e.message);
        return 1;
    }

    if (!strcmp(cmd, "check")) {
        printf("OK: %s\n", path);
    } else if (!strcmp(cmd, "json")) {
        char *out = NULL;
        size_t n;
        write_json_mode(d, &out, &n, pretty);
        puts(out ? out : "");
        free(out);
    } else if (!strcmp(cmd, "dump")) {
        char *out = NULL;
        size_t n;
        fst_write_fst(d, &out, &n, &e);
        fputs(out ? out : "", stdout);
        free(out);
    } else {
        fprintf(stderr, "error: unknown command %s\n", cmd);
        fst_document_free(d);
        return 2;
    }

    fst_document_free(d);
    return 0;
}

#endif /* FST_NO_MAIN */