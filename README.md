# SIMSelect

Search tool that helps School of Nursing faculty find simulation equipment by what they want to
teach (for example "airway emergency"). Simulation staff keep the equipment list up to date
through a password-protected staff area.

Built with Python (Flask) and a SQLite database. No other software is needed.

## Run it

You need Python 3.9 or newer. In a terminal, open the folder that contains `app.py`, then:

```
pip install flask (if you do not have flask installed)
(optional) python -m flask --app app create-admin yourname
python -m flask --app app run
```

The second command creates a staff login. It asks for a password of 12+ characters, and nothing
shows on screen as you type. Then open <http://localhost:5000>. Press `Ctrl` + `C` to stop.

If `python` isn't found, try `python3`.

## Staff area

Select **Staff sign in** (top right of the site). From there staff can add, edit, and delete
equipment, upload photos, and download a backup.

- **Links** go one per line as `Title | https://address`. 
- To hide an item without deleting it, uncheck **Show on the public site**.

Manage logins from the terminal:

```
python -m flask --app app create-admin yourname    (new login, or reset a password)
python -m flask --app app delete-admin yourname    (remove a login)
```

## Index

```
app.py        app setup, public routes, security headers, staff-login commands
admin.py      staff area
db.py         database
templates/    pages            static/js/search.js    search synonyms (SYNONYM_GROUPS)
static/       css, js, photos  data/                  starting inventory (first run only)
```

On first run the database is created in `instance/` from `data/equipment.seed.json`. After that
the database is the source of truth. To start over, stop the site and delete `instance/`.
