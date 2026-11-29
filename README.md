# CateMate 🐱

 CateMate is a web app where cat owners make profiles for themselves and their cats, 
 browse cats nearby that would be good mates, and message the owners directly. 
 It's for cat owners looking for a breeding match who want a safer, 
 more organized option than social media, with privacy controls such as choosing which users can message them.

**Live demo:** https://catemate.onrender.com/ (API docs at [/docs](https://catemate.onrender.com/docs))
Log in with `anna@example.com` / `password123`. This is a free test deployment: the first visit after a
quiet period can take up to a minute, and data resets to the seeded demo data on every restart.

---

## The problem

Finding a mate for your cat is surprisingly hard. 
Most owners resort to asking friends and family or posting on social media, 
hoping someone in their area has a compatible cat. 
There is no dedicated platform for this, and the process is slow, unreliable, and limited to your social circle.

## The solution

CateMate provides a dedicated and secure environment for cat owners 
to find suitable mates for their cats. The platform allows users to:

- Create a personal owner profile with location information and communication preferences
- Control who can contact them by selecting the gender of users from whom they wish to receive messages
- Create a detailed profile for their cat, including name, age, breed, color, gender, location, and health information
- Upload photos to showcase their cat
- Browse compatible cats available for mating in their area
- Connect and communicate directly with other owners through the platform
- Join a community built around trust, privacy, and respectful interactions

By combining cat matchmaking with user-focused safety features, 
CateMate offers a more reliable alternative to social media groups and informal networks.

---

## Tech stack

- **Backend** — FastAPI
- **Database** — SQLite with SQLModel
- **Authentication** — JWT (JSON Web Tokens) via `python-jose`
- **Image storage** — Cloudinary
- **Password hashing** — bcrypt
- **Package manager** — uv
- **Testing** — pytest, plus Node's built-in test runner for `frontend/shared.js`

---

## Project structure

```
CateMate/
├── models/         
│   ├── owner.py
│   ├── cat.py
│   ├── catphoto.py
│   ├── breed.py
│   ├── city.py
│   └── country.py
├── routers/         
│   ├── owners.py
│   ├── cats.py
│   ├── seed.py
│   ├── cities.py
│   └── countries.py
│   └── breeds.py
├── schemas/         
│   ├── owner.py
│   ├── cat.py
│   ├── catphoto.py
│   ├── city.py
│   └── country.py
│   └── breed.py
├── utils/           
│   ├── auth.py
│   ├── hashing.py
│   └── cloudinary.py
├── tests/           
│   ├── conftest.py
│   └── test_cats.py
├── seeds/         
│   ├── seed_breed.py
│   ├── seed_cat.py
│   ├── seed_city.py
│   ├── seed_country.py
│   ├── seed_owner.py
├── main.py
├── db.py
├── db_init.py
└── seed_breed.py
```

---

## Getting started

### Prerequisites

- Python 3.12+
- [uv](https://github.com/astral-sh/uv)
- A [Cloudinary](https://cloudinary.com) account

### Installation

```bash
# clone the repo
git clone https://github.com/Basantmorsi/CateMate.git
cd CateMate

# install dependencies
uv sync
```

- No Node or npm. The frontend is plain HTML/JS in frontend/, served by FastAPI at http://127.0.0.1:8000.
- It loads Vue 3 and Vuetify 3 from CDNs, so you need an internet connection or the pages won't render.

### Environment variables

Create a `.env` file in the project root:

```env
CLOUDINARY_CLOUD_NAME=your_cloud_name
CLOUDINARY_API_KEY=your_api_key
CLOUDINARY_API_SECRET=your_api_secret
SECRET_KEY=your_jwt_secret_key
```

Copy `.env.example` to `.env` and fill it in. `SECRET_KEY` is required (the app will not start without it); generate one with `openssl rand -hex 32`. `.env` is not tracked by git.

### Run the app

```bash
uv run uvicorn CateMate.main:app --reload
```

The API will be available at `http://127.0.0.1:8000` and the interactive docs at `http://127.0.0.1:8000/docs`.

### Seed the database

```bash
# seed breeds and other initial data
POST /seed/breed
```
-Demo login: every seeded owner uses the password password123, for example anna@example.com / password123.

### Schema changes

The app creates tables with `SQLModel.metadata.create_all`, which does **not** add new columns to an existing `catemate.db`. There is no migration tool yet, so apply schema changes by hand (or delete `catemate.db` and reseed).


**2026-10-20 — `cat.created_at`** (used to order the Liked Cats page, newest cat first)

1. Stop the server: `--reload` restarts as soon as the model changes, and cat queries fail until the column exists.
2. Back up `catemate.db` to a location outside the repo.
3. Check `PRAGMA table_info(cat);` — skip step 4 if `created_at` is already there.
4. Run (existing cats get the migration time as their date):
   ```sql
   ALTER TABLE cat ADD COLUMN created_at DATETIME NOT NULL
     DEFAULT '2026-10-20 11:01:09.046304';
   ```
5. Verify `PRAGMA table_info(cat);` shows `created_at` with `notnull = 1` and the cat count is unchanged.

**2026-11-28 — `city.latitude` / `city.longitude`** (city centre; owners default to it when they don't pick a spot)

1. Stop the server.
2. Back up `catemate.db` to a location outside the repo.
3. Check `PRAGMA table_info(city);` — skip step 4 if `latitude` and `longitude` are already there.
4. Run, then set the centre of every city and copy it to owners that have no coordinates:
   ```sql
   ALTER TABLE city ADD COLUMN latitude FLOAT;
   ALTER TABLE city ADD COLUMN longitude FLOAT;
   UPDATE city SET latitude = 48.137, longitude = 11.575 WHERE name = 'Munich';  -- repeat per city
   UPDATE owner SET
     latitude  = (SELECT latitude  FROM city WHERE city.id = owner.city_id),
     longitude = (SELECT longitude FROM city WHERE city.id = owner.city_id)
   WHERE latitude IS NULL;
   ```
5. Verify `PRAGMA table_info(city);` shows both columns and `SELECT COUNT(*) FROM owner WHERE latitude IS NULL;` returns 0.

**2026-11-29 — `owner.deleted_at`** (set when an owner deletes their account; the row stays as an empty "Deleted account" placeholder)

1. Stop the server, or expect owner queries to fail until step 4 is done (`--reload` picks up the model change at once).
2. Back up `catemate.db` to a location outside the repo.
3. Check `PRAGMA table_info(owner);` — skip step 4 if `deleted_at` is already there.
4. Run (existing owners get no value, meaning "not deleted"):
   ```sql
   ALTER TABLE owner ADD COLUMN deleted_at DATETIME;
   ```
5. Verify `PRAGMA table_info(owner);` shows `deleted_at` and the owner count is unchanged.

---

## API overview

### Authentication
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/owners/register` | Register a new owner (password at least 8 characters) |
| POST | `/owners/login` | Login and receive a JWT token |
| GET | `/owners/` | Names of all owners (`id`, `name`, `deleted`). Needs a login |
| DELETE | `/owners/me` | Delete my account (body: `{"password": "..."}`). Deletes my cats with every photo (Cloudinary and database) and my likes, wipes my personal details and keeps an empty "Deleted account" placeholder so others keep their conversations |

### Cats
| Method | Endpoint                 | Description                                       |
|--------|--------------------------|---------------------------------------------------|
| GET | `/cats/`                 | Get all cats for the logged-in owner              |
| POST | `/cats/`                 | Create a new cat profile  for the logged-in owner |
| GET | `/cats/{cat_id}`         | Get a specific cat                                |
| PATCH | `/cats/{cat_id}`         | Update a cat profile                              |
| DELETE | `/cats/{cat_id}`        | Delete your cat with all its photos (Cloudinary and database) and likes; messages about it stay without the link |
| GET | `/cats/city/{city_id}`   | Get cats in a specific city                       |
| GET | `/cats/breed/{breed_id}` | Get cats with specific breed                      |



### Cat photos
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/cats/{cat_id}/images` | Upload a photo for a cat |
| GET | `/cats/{cat_id}/images` | Get all photos for a cat |
| GET | `/cats/{cat_id}/images/{image_id}` | View a specific photo |
| DELETE | `/cats/{cat_id}/images/{image_id}` | Delete a photo |

### Breeds
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/breeds/` | Get all available breeds |

### Input rules
Invalid input gets a `422` that names the field. Text is trimmed first, so a value of only spaces counts as empty.

| Field | Rule |
|-------|------|
| Owner email | Valid email address, stored in lower case. Login ignores upper/lower case |
| Owner password | At least 8 characters (register and change password) |
| Owner name | 1–100 characters |
| Owner age | 18–120, or empty |
| Owner bio | Up to 500 characters |
| Owner phone | Up to 30 characters: digits, spaces, `+`, `-`, `(` and `)` |
| Cat name | 1–50 characters |
| Cat colour | 1–30 characters |
| Cat age | 0–40 |
| Cat notes | Up to 500 characters |
| Message | 1–2000 characters |
| Cat photo | An image file, at most 10 MB |

---

## Running tests

```bash
uv run pytest -v

# frontend helpers in shared.js (Node 18+, no npm packages needed)
node --test tests/js/*.test.mjs
```

Tests use an in-memory SQLite database — your real database is never touched.

---

## Roadmap

- [ ] Browse and search cats by location, breed, and gender
- [ ] Creating a list of liked cats
- [ ] Messaging between owners
- [ ] Cat match/like system
- [ ] Push notifications
- [ ] Mobile app

---


