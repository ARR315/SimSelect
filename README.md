# SIMSelect

SIMSelect helps School of Nursing faculty find the right simulation equipment. A faculty member
types what they want to teach (for example "airway emergency" or "labor and delivery") and the
site shows matching equipment with photos, storage location, quantity, and links to manuals and
how-to videos.

Simulation staff keep the information up to date through a password-protected staff area.

This guide has five parts:

1. [Using the site](#1-using-the-site) (faculty)
2. [Updating equipment](#2-updating-equipment-staff) (staff)
3. [First-time setup](#3-first-time-setup) (whoever installs it)
4. [Troubleshooting](#4-troubleshooting)
5. [Putting the site online](#5-putting-the-site-online)

---

## 1. Using the site

1. Open the SIMSelect page.
2. Type what you are trying to teach, such as `newborn`, `IV insertion`, or `cardiac arrest`.
3. Select **Find equipment**.
4. Each result says **why it matched**. Select **View details** to see photos, storage location,
   quantity, and manuals or how-to videos.

Tips: you do not need to know the equipment name. Small typos are fixed automatically. If
nothing matches, try a related word or fewer words.

---

## 2. Updating equipment (staff)

### Signing in

1. Open the SIMSelect page.
2. Select **Staff sign in** 
3. Enter your username and password.

Use **← Back to SIMSelect** on the sign-in page to return to the public site. If you do not have
a login, ask whoever manages the site to create one (see [Create a staff login](#create-a-staff-login)).

After five wrong passwords in a row, sign-in is blocked for 15 minutes.

### The equipment list

After signing in you see every item in a table. Use **Find by name** to search it.

- **Edit** opens an item so you can change it.
- **Delete** removes an item (you will be asked to confirm).
- **+ Add equipment** creates a new item.

### Adding or editing an item

Fill in what you know and select **Save changes** (or **Add item** for a new one). Only the
**Name** is required.

| Field | What to put |
|---|---|
| Name | What staff and faculty call it |
| Category | Pick a suggestion or type a new one |
| Storage location | Where to find it, such as "Room 221" or "4th Floor" |
| Quantity on hand | A whole number. Leave blank if unknown |
| Description | One or two plain sentences about what it is and how it is used |
| Capabilities | What it can simulate, one per line |
| Search keywords | Words faculty might type to find it, one per line (this is the most useful box for search) |
| What comes with it | Accessories and parts, one per line |
| Links | Manuals, how-to videos, and other resources (see below) |
| Show on the public site | Uncheck to hide the item without deleting it |

**Links:** put one link per line, written as the title, then a `|` character, then the web address:

```
MamaAnne how-to video | https://example.com/mamaanne-video
Laerdal user guide | https://example.com/guide.pdf
```

Manuals, videos, and anything else all show together in one "Manuals and how-to videos" section.
Addresses must start with `http://` or `https://`.

### Photos

Open an item, then scroll to **Photos**.

- Choose a JPG, PNG, or WebP file (up to 5 MB), describe the photo in a few words (this is read
  aloud to people who use screen readers), and select **Upload photo**.
- **Make main** chooses the photo shown on the search results.
- **Remove** takes a photo off the item.

### Hide or delete?

- **Hide** (uncheck "Show on the public site") keeps the item for later. Good for equipment that
  is out for repair or not currently available.
- **Delete** removes it for good. This cannot be undone.

### Backup

Select **Download backup** in the staff menu to save every item as a file. Do this now and then,
and before making big changes.

---

## 3. First-time setup

This is done once, by one person, on the computer that will run the site.

### Step 1: Install Python

You need Python 3.9 or newer. Download it from <https://www.python.org/downloads/>.
**On Windows, tick "Add Python to PATH" on the first installer screen.**

### Step 2: Open a terminal in the project folder

The project folder is the one that contains `app.py`.

- **Windows:** open the folder in File Explorer, right-click an empty area, and choose
  **Open in Terminal**.
- **Mac:** right-click the folder and choose **New Terminal at Folder**.

To check you are in the right place, type `dir` (Windows) or `ls` (Mac). You should see
`app.py`, `admin.py`, and `README.md` in the list.

### Step 3: Install what the site needs

```
python -m pip install -r requirements.txt
```

If you see "python is not recognized" (Windows) or "command not found" (Mac), try `python3`
instead of `python` in every command in this guide.

### Create a staff login

```
python -m flask --app app create-admin yourname
```

Replace `yourname` with the username you want. Then:

1. It asks for a password. **Nothing will appear on screen as you type. That is normal.**
2. Use at least 12 characters.
3. Type it again to confirm.
4. You should see: `Created staff account yourname.`

To add more people, run the command again with a different username. To **reset a password**,
run it again with the existing username and choose a new password.

### Remove a staff login

When someone no longer needs access:

```
python -m flask --app app delete-admin yourname
```

It asks you to confirm by typing `y`. 

### Step 4: Start the site

```
python -m flask --app app run
```

Leave this window open. Then open <http://localhost:5000> in a web browser.

To stop the site, click the terminal window and press `Ctrl` + `C`.

Staff accounts are saved in the database, so you only create them once. If the site is moved to
a different computer or a web host, create the accounts again there.

---

## 4. Troubleshooting

| What you see | What it means and what to do |
|---|---|
| `Could not import 'create-admin'` | The command is missing `app` after `--app`. Use exactly `python -m flask --app app create-admin yourname` |
| `Could not import 'app'` or `No such file` | You are in the wrong folder. Open the terminal in the folder that contains `app.py` |
| `No module named flask` | Run `python -m pip install -r requirements.txt` |
| `python is not recognized` / `command not found` | Try `python3`. On Windows, reinstall Python and tick "Add Python to PATH" |
| `externally-managed-environment` | Run `python -m pip install --user -r requirements.txt`. If that fails, ask a technical teammate to set up a virtual environment |
| `Address already in use` | The site is already running in another window. Close it, or use `python -m flask --app app run --port 5001` and open `http://localhost:5001` |
| Password is rejected when creating a login | It must be at least 12 characters |
| "Incorrect username or password" | Check spelling (the password is case-sensitive). To reset it, run the create command again with the same username |
| "Too many failed attempts" | Wait 15 minutes, or stop and restart the site |
| A page says "Your form expired" | Reload the page and try again |
| An uploaded photo is rejected | Use a real JPG, PNG, or WebP under 5 MB, and fill in the description |
| The search page says it could not load the equipment list | Refresh the page. If it keeps happening, make sure the site is still running |

---

## 5. Putting the site online

This part is for whoever hosts the site

1. Choose a host that runs Python **and keeps files between restarts.** Two places must be saved:
   the `instance` folder (the database and staff accounts) and `static/images/equipment`
   (uploaded photos). If the host wipes its disk on restart, staff edits will be lost.
2. Install the requirements and use a production server instead of the test one above, for
   example `pip install gunicorn` then `gunicorn "app:create_app()"` (on Windows use `waitress`).
3. Serve the site over HTTPS.
4. Set these as environment variables on the host before starting the site:
   - `SIMSELECT_SECRET_KEY` (**required**): a long random string that protects staff sign-ins.
     Make one with `python -c "import secrets; print(secrets.token_hex(32))"`.
   - `SIMSELECT_HTTPS` set to `1`: tells the site it is served over HTTPS, so the staff sign-in
     cookie is marked secure. Set it only when the site really is on HTTPS. Over plain `http://`
     staff would not be able to sign in.
5. Create the staff logins on the server (see [Create a staff login](#create-a-staff-login)).
6. `/healthz` returns `{"status":"ok"}` and can be used for health checks.
7. **Back up regularly:** use **Download backup**, and also copy the `instance` folder and the
   photos folder.

### Putting it in Canvas

Canvas can show the public page inside a course page as long as the site uses HTTPS. The staff
area can never be embedded.
---

## For developers

Run the automated tests with `python -m unittest discover -s tests -v`. Add `--debug` to the run
command while developing.

```
app.py            app setup, public pages, API, security headers, create-admin command
admin.py          staff area: sign-in, list, add/edit/delete, photos, backup
db.py             database tables and queries
templates/        index.html (public) and admin/ pages
static/js/        app.js (screens and navigation), search.js (synonyms, typo fixes, ranking)
static/css/       styles.css (public), admin.css (staff)
static/images/    equipment photos
data/             equipment.seed.json (loaded the first time the site starts)
tests/            automated tests
```

On first start the site creates its database in `instance/` and loads the starting inventory
from `data/equipment.seed.json`. After that the database is the source of truth, and editing the
seed file changes nothing. To start over, stop the site and delete the `instance` folder (this
also deletes staff accounts).

Search synonyms (for example "cardiac arrest" also finding CPR and defibrillator) are listed in
`SYNONYM_GROUPS` at the top of `static/js/search.js`. Nursing faculty should review and extend
them.
