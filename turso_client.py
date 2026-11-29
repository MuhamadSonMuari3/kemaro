import os
import json
import urllib.request
import urllib.error

class TursoRow(dict):
    """Row object yang mendukung akses via key ['name'] maupun indeks [0] dan attribute .name"""
    def __init__(self, cols, values):
        super().__init__()
        self._cols = cols
        self._values = values
        for c, v in zip(cols, values):
            self[c] = v

    def __getitem__(self, item):
        if isinstance(item, int):
            return self._values[item]
        return super().__getitem__(item)

    def __getattr__(self, name):
        if name in self:
            return self[name]
        raise AttributeError(f"'TursoRow' object has no attribute '{name}'")


class TursoCursor:
    def __init__(self, conn):
        self.conn = conn
        self.description = None
        self._rows = []
        self._idx = 0
        self.lastrowid = None
        self.rowcount = 0

    def execute(self, sql, params=None):
        if params is None:
            params = []
        elif isinstance(params, (tuple, list)):
            params = list(params)
        elif isinstance(params, dict):
            pass

        # Format parameter untuk Turso hrana / pipeline v2
        formatted_args = []
        for p in params:
            if p is None:
                formatted_args.append({"type": "null"})
            elif isinstance(p, int):
                formatted_args.append({"type": "integer", "value": str(p)})
            elif isinstance(p, float):
                formatted_args.append({"type": "float", "value": p})
            elif isinstance(p, (bytes, bytearray)):
                import base64
                formatted_args.append({"type": "blob", "base64": base64.b64encode(p).decode('utf-8')})
            else:
                formatted_args.append({"type": "text", "value": str(p)})

        req_body = {
            "requests": [
                {
                    "type": "execute",
                    "stmt": {
                        "sql": sql,
                        "args": formatted_args
                    }
                },
                {"type": "close"}
            ]
        }

        data = json.dumps(req_body).encode('utf-8')
        req = urllib.request.Request(
            self.conn.endpoint,
            headers={
                "Authorization": f"Bearer {self.conn.auth_token}",
                "Content-Type": "application/json"
            },
            data=data
        )

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                res_data = json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            err_msg = e.read().decode('utf-8')
            raise Exception(f"Turso HTTP Error {e.code}: {err_msg}")
        except Exception as e:
            raise Exception(f"Turso Connection Error: {str(e)}")

        results = res_data.get("results", [])
        if not results:
            return self

        exec_res = results[0]
        if exec_res.get("type") == "error":
            raise Exception(exec_res.get("error", {}).get("message", "Unknown Turso Error"))

        res_obj = exec_res.get("response", {}).get("result", {})
        cols = [c["name"] for c in res_obj.get("cols", [])]
        self.description = [(c, None, None, None, None, None, None) for c in cols]
        self.lastrowid = res_obj.get("last_insert_rowid")
        self.rowcount = res_obj.get("affected_row_count", 0)

        raw_rows = res_obj.get("rows", [])
        parsed_rows = []
        for r in raw_rows:
            row_vals = []
            for cell in r:
                c_type = cell.get("type")
                if c_type == "null":
                    row_vals.append(None)
                elif c_type == "integer":
                    row_vals.append(int(cell.get("value", 0)))
                elif c_type == "float":
                    row_vals.append(float(cell.get("value", 0.0)))
                elif c_type == "text":
                    row_vals.append(cell.get("value", ""))
                elif c_type == "blob":
                    import base64
                    row_vals.append(base64.b64decode(cell.get("base64", "")))
                else:
                    row_vals.append(cell.get("value"))
            parsed_rows.append(TursoRow(cols, row_vals))

        self._rows = parsed_rows
        self._idx = 0
        return self

    def executescript(self, script):
        statements = [s.strip() for s in script.split(';') if s.strip()]
        for stmt in statements:
            self.execute(stmt)
        return self

    def fetchone(self):
        if self._idx < len(self._rows):
            row = self._rows[self._idx]
            self._idx += 1
            return row
        return None

    def fetchall(self):
        remaining = self._rows[self._idx:]
        self._idx = len(self._rows)
        return remaining


class TursoConnection:
    def __init__(self, db_url, auth_token):
        # Konversi libsql:// URL ke https:// endpoint pipeline v2
        clean_url = db_url.replace("libsql://", "https://").replace("http://", "https://").rstrip("/")
        if not clean_url.endswith("/v2/pipeline"):
            clean_url = f"{clean_url}/v2/pipeline"
        self.endpoint = clean_url
        self.auth_token = auth_token
        self.row_factory = None

    def cursor(self):
        return TursoCursor(self)

    def execute(self, sql, params=None):
        cur = self.cursor()
        return cur.execute(sql, params)

    def executescript(self, script):
        cur = self.cursor()
        return cur.executescript(script)

    def commit(self):
        pass

    def close(self):
        pass
