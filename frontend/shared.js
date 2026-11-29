// Shared CateMate frontend pieces, loaded via <script src="/shared.js"></script>
// after Vue + Vuetify. Each page builds Vuetify via cmVuetify() and registers
// the nav with:
//   const vuetify = cmVuetify()
//   createApp({...}).use(vuetify).component('app-nav', CmNav).mount('#app')

// The single source of truth for the app's palette. Edit colors here to
// restyle the whole app. Components reference `primary` / `secondary`,
// never literal color names.
function cmVuetify() {
  const { createVuetify } = Vuetify
  return createVuetify({
    theme: {
      defaultTheme: 'grape',
      themes: {
        grape: {
          dark: false,
          colors: {
            primary: '#6A1B9A',
            secondary: '#EC407A',
            surface: '#FFFFFF',
            background: '#F5F0F7',
          },
        },
      },
    },
  })
}

// The saved login token while it is still valid, otherwise null (no token,
// unreadable, or past its expiry time). Uses the expiry time inside the token,
// so no request is needed. An expired token is left in place: protected pages
// then get a 401 from cmFetch and show "Your session expired" on the login page.
// A token the server rejects for another reason (e.g. a changed key) is only
// caught by that 401.
function cmValidToken() {
  const token = localStorage.getItem('cm_token')
  if (!token) return null
  try {
    const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    const { exp } = JSON.parse(atob(payload))
    return typeof exp === 'number' && exp * 1000 > Date.now() ? token : null
  } catch (e) {
    return null
  }
}

const CmNav = {
  // `current` is the page key so the nav can hide the link to the page you're on.
  // One of: home | browse | my-cats | liked | messages | profile | login | register
  props: {
    current: { type: String, default: '' },
  },
  data() {
    return {
      loggedIn: !!cmValidToken(),
    }
  },
  methods: {
    logout() {
      localStorage.removeItem('cm_token')
      window.location.href = '/'
    },
  },
  template: `
    <v-app-bar color="primary" elevation="2">
      <v-app-bar-title>
        <a href="/" style="color:inherit;text-decoration:none;">
          <v-icon icon="mdi-cat" class="mr-2"></v-icon>CateMate
        </a>
      </v-app-bar-title>
      <template v-slot:append>
        <v-btn v-if="current !== 'browse'" href="/browse.html" variant="text" prepend-icon="mdi-magnify">Browse</v-btn>
        <template v-if="loggedIn">
          <v-btn v-if="current !== 'my-cats'" href="/my-cats.html" variant="text" prepend-icon="mdi-cat">My Cats</v-btn>
          <v-btn v-if="current !== 'liked'" href="/liked.html" variant="text" prepend-icon="mdi-heart">Liked</v-btn>
          <v-btn v-if="current !== 'messages'" href="/messages.html" variant="text" prepend-icon="mdi-email">Messages</v-btn>
          <v-btn v-if="current !== 'profile'" href="/profile.html" variant="text" prepend-icon="mdi-account-circle">Profile</v-btn>
          <v-btn @click="logout" variant="text" prepend-icon="mdi-logout">Logout</v-btn>
        </template>
        <template v-else>
          <v-btn v-if="current !== 'login'" href="/login.html" variant="text">Login</v-btn>
          <v-btn v-if="current !== 'register'" href="/register.html" variant="outlined" color="white" class="ml-2">Register</v-btn>
        </template>
      </template>
    </v-app-bar>
  `,
}

// Map picker (Leaflet + OpenStreetMap, no API key). Load Leaflet's CSS and JS
// before this file on pages that use it.
//
//   const picker = cmLocationPicker('map', {
//     lat, lng,            // current pin, or null for none
//     cityLat, cityLng,    // centre used when there is no pin
//     onChange(lat, lng),  // called with the pin rounded to 2 decimals (~1 km)
//     readonly: false,     // true = preview only, no clicking or dragging
//   })
//   picker.setPin(lat, lng)      // move the pin (null, null removes it)
//   picker.setCity(lat, lng)     // re-centre the map without a pin
//   picker.invalidate()          // call after the map's container becomes visible
//   picker.destroy()             // call before the map's element is removed
const CM_LOCATION_HINT = 'Pick a spot near you, not your exact address. Other owners will only see an approximate distance.'

function cmRound2(value) {
  return Math.round(value * 100) / 100
}

function cmLocationPicker(elementId, options) {
  const { lat, lng, cityLat, cityLng, onChange, readonly } = options
  const hasPin = lat != null && lng != null
  const start = hasPin ? [lat, lng] : (cityLat != null ? [cityLat, cityLng] : [50.5, 10])
  const zoom = hasPin || cityLat != null ? 11 : 4

  const map = L.map(elementId, {
    dragging: true,
    scrollWheelZoom: !readonly,
  }).setView(start, zoom)
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 18,
    attribution: '&copy; OpenStreetMap contributors',
  }).addTo(map)

  let marker = null
  function place(la, ln, notify) {
    const r = [cmRound2(la), cmRound2(ln)]
    if (!marker) {
      marker = L.marker(r, { draggable: !readonly }).addTo(map)
      if (!readonly) {
        marker.on('dragend', () => {
          const p = marker.getLatLng()
          place(p.lat, p.lng, true)
        })
      }
    } else {
      marker.setLatLng(r)
    }
    if (notify && onChange) onChange(r[0], r[1])
  }

  if (hasPin) place(lat, lng, false)
  if (!readonly) map.on('click', e => place(e.latlng.lat, e.latlng.lng, true))

  return {
    setPin(la, ln) {
      if (la == null || ln == null) {
        if (marker) { marker.remove(); marker = null }
        return
      }
      place(la, ln, false)
      map.setView([la, ln], map.getZoom())
    },
    setCity(la, ln) {
      if (la != null && ln != null) map.setView([la, ln], 11)
    },
    invalidate() { map.invalidateSize() },
    destroy() { map.remove() },
  }
}


// fetch() for pages that need a login: adds the token, and when the server says
// 401 (expired or invalid) it drops the stale token and sends the visitor to
// login with a message. The returned promise then never settles, so the calling
// code does not carry on with a response it cannot use. Other statuses are
// returned untouched, so each page keeps its own error messages.
async function cmFetch(url, options = {}) {
  const headers = { ...(options.headers || {}), Authorization: `Bearer ${localStorage.getItem('cm_token')}` }
  const res = await fetch(url, { ...options, headers })
  if (res.status === 401) {
    localStorage.removeItem('cm_token')
    window.location.href = '/login.html?expired=1'
    return new Promise(() => {})
  }
  return res
}


// Readable text for an error response body. 400/404/409 send a string;
// 422 sends a list of {loc, msg}, shown as "name: String should have at least 1 character".
function cmErrorText(data, fallback = 'Something went wrong.') {
  const detail = data && data.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) {
    return detail.map(d => {
      const field = (d.loc || []).slice(1).join('.')  // drop "body"
      const msg = String(d.msg || '').replace(/^Value error, /, '')
      return field ? `${field}: ${msg}` : msg
    }).join('; ')
  }
  return fallback
}


// Owner form checks run in the browser as the user leaves a field, keyed by the
// API's field names. They mirror the server's rules in schemas/owner.py, which
// stay in charge: the server checks again and its answer is shown too.
// Each rule returns true or the message to show (Vuetify's :rules format).
const CM_OWNER_MESSAGES = {
  name: 'Enter your name (up to 100 characters)',
  email: 'Enter a valid email address',
  password: 'Use at least 8 characters',
  age: 'Age must be 18–120',
  city_id: 'A city must be selected',
}

const CM_OWNER_RULES = {
  name: v => {
    const length = String(v ?? '').trim().length
    return (length >= 1 && length <= 100) || CM_OWNER_MESSAGES.name
  },
  // Looser than the server's check; rare addresses it lets through are still refused there.
  email: v => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(v ?? '').trim()) || CM_OWNER_MESSAGES.email,
  password: v => String(v ?? '').length >= 8 || CM_OWNER_MESSAGES.password,
  // Optional: empty is fine, otherwise a whole number from 18 to 120.
  age: v => v == null || v === '' || (Number.isInteger(v) && v >= 18 && v <= 120) || CM_OWNER_MESSAGES.age,
  city_id: v => (v != null && v !== '') || CM_OWNER_MESSAGES.city_id,
}


// Server errors grouped by form field, so a page can show each one under its
// field: { fields: { name: '...', city_id: '...' }, general: ['...'] }.
// Only the first problem per field is kept. Errors that are not about one
// field (and plain-string errors such as 409) go to `general`.
function cmFieldErrors(data) {
  const fields = {}
  const general = []
  const detail = data && data.detail
  if (typeof detail === 'string') general.push(detail)
  if (Array.isArray(detail)) {
    for (const d of detail) {
      const field = (d.loc || [])[1]  // loc is ["body", field, ...]
      const msg = String(d.msg || '').replace(/^Value error, /, '')
      if (!field) general.push(msg)
      else if (!(field in fields)) fields[field] = msg
    }
  }
  return { fields, general }
}
