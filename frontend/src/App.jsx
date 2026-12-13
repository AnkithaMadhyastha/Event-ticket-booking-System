
import { useState, useEffect } from 'react'
import api from './services/api'
import {
  CalendarDays,
  MapPin,
  Ticket,
  Search,
  Sparkles,
  ArrowRight,
  Clock,
  Menu,
  X,
} from 'lucide-react'

export default function App() {
  const [events, setEvents] = useState([])
  const [loading, setLoading] = useState(true)
  const [apiError, setApiError] = useState('')

  useEffect(() => {
    api.get('/api/events/upcoming')
      .then((response) => setEvents(response.data))
      .catch((error) => {
        console.error('Could not load events:', error)
        setApiError('Unable to load events. Please try again.')
      })
      .finally(() => setLoading(false))
  }, [])

  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('All')
  const [mobileMenu, setMobileMenu] = useState(false)
  const [bookingMessage, setBookingMessage] = useState('')
  const [myBookings, setMyBookings] = useState([])
  const [showBookings, setShowBookings] = useState(false)
  const [myTickets, setMyTickets] = useState([])
  const [showTickets, setShowTickets] = useState(false)
  const [bookingLoading, setBookingLoading] = useState(false)

  const [authMode, setAuthMode] = useState('')
  const [authEmail, setAuthEmail] = useState('')
  const [authPassword, setAuthPassword] = useState('')
  const [authMessage, setAuthMessage] = useState('')
  const [authLoading, setAuthLoading] = useState(false)
  const [loggedInEmail, setLoggedInEmail] = useState(
    localStorage.getItem('eventify_email') || ''
  )
  const [isAdmin, setIsAdmin] = useState(false)
  const [showAdminDashboard, setShowAdminDashboard] = useState(false)
  const [adminEvents, setAdminEvents] = useState([])
  const [adminMessage, setAdminMessage] = useState('')
  const [adminLoading, setAdminLoading] = useState(false)
  const [editingEventId, setEditingEventId] = useState(null)
  const [adminEventForm, setAdminEventForm] = useState({
    event_code: '',
    title: '',
    description: '',
    venue: '',
    category: '',
    event_date: '',
    total_seats: 100,
    ticket_price: 0,
  })
  const [verifyTicketCode, setVerifyTicketCode] = useState('')

  useEffect(() => {
    if (!localStorage.getItem('eventify_token')) {
      setIsAdmin(false)
      return
    }

    api.get('/api/auth/me')
      .then((response) => {
        setIsAdmin(response.data.is_admin === true)
      })
      .catch(() => {
        setIsAdmin(false)
      })
  }, [loggedInEmail])

  const handleAuth = async (e) => {
    e.preventDefault()
    setAuthLoading(true)
    setAuthMessage('')

    try {
      const endpoint = authMode === 'register'
        ? '/api/auth/register'
        : '/api/auth/login'

      const response = await api.post(endpoint, {
        email: authEmail,
        password: authPassword,
      })

      if (authMode === 'register') {
        setAuthMessage('Registration successful! Please log in.')
        setAuthMode('login')
      } else {
        localStorage.setItem('eventify_token', response.data.access_token)
        localStorage.setItem('eventify_email', authEmail)
        setLoggedInEmail(authEmail)
        try {
          const profile = await api.get('/api/auth/me')
          setIsAdmin(profile.data.is_admin === true)
        } catch {
          setIsAdmin(false)
        }
        setAuthMessage('Login successful!')
        setTimeout(() => setAuthMode(''), 800)
      }
    } catch (error) {
      setAuthMessage(
        error.response?.data?.detail || 'Something went wrong. Please try again.'
      )
    } finally {
      setAuthLoading(false)
    }
  }


  const handleBookNow = async (event) => {
    if (!localStorage.getItem('eventify_token')) {
      setAuthMode('login')
      setAuthMessage('Please log in to book tickets.')
      return
    }

    const tickets = Number(window.prompt('Enter number of tickets:', '1'))
    if (!Number.isInteger(tickets) || tickets < 1) return

    setBookingLoading(true)
    setBookingMessage('')

    try {
      // Create the booking and pending payment.
      const bookingResponse = await api.post(
        `/api/events/${event.id}/book`,
        { tickets }
      )

      const booking = bookingResponse.data

      // Load Razorpay Checkout.
      const loaded = await new Promise((resolve) => {
        if (window.Razorpay) {
          resolve(true)
          return
        }

        const script = document.createElement('script')
        script.src = 'https://checkout.razorpay.com/v1/checkout.js'
        script.onload = () => resolve(true)
        script.onerror = () => resolve(false)
        document.body.appendChild(script)
      })

      if (!loaded) {
        setBookingMessage(
          `Booking #${booking.id} created, but checkout could not load. Payment is pending.`
        )
        return
      }

      // Create a Razorpay order using the payment ID from the booking.
      const orderResponse = await api.post(
        `/api/payments/${booking.payment.id}/create-order`
      )

      const order = orderResponse.data

      const options = {
        key: order.key_id,
        amount: order.amount,
        currency: order.currency,
        name: 'Eventify',
        description: event.title,
        order_id: order.order_id,
        prefill: {
          email: loggedInEmail,
        },
        theme: {
          color: '#7c3aed',
        },
        handler: async (paymentResponse) => {
          try {
            const verification = await api.post('/api/payments/verify', {
              razorpay_order_id: paymentResponse.razorpay_order_id,
              razorpay_payment_id: paymentResponse.razorpay_payment_id,
              razorpay_signature: paymentResponse.razorpay_signature,
            })

            setBookingMessage(
              `Payment successful! Booking #${verification.data.booking_id} is confirmed. Your tickets and QR codes have been generated.`
            )

            const bookingsResponse = await api.get('/api/bookings/me')
            setMyBookings(bookingsResponse.data)
            setShowBookings(true)
          } catch (error) {
            setBookingMessage(
              error.response?.data?.detail ||
              'Payment verification failed. Please contact support.'
            )
          }
        },
        modal: {
          ondismiss: () => {
            setBookingMessage(
              `Checkout closed. Booking #${booking.id} remains pending until payment is completed.`
            )
          },
        },
      }

      const checkout = new window.Razorpay(options)

      checkout.on('payment.failed', (failure) => {
        setBookingMessage(
          failure.error?.description || 'Payment failed. Your booking remains pending.'
        )
      })

      checkout.open()
      setShowBookings(false)
    } catch (error) {
      setBookingMessage(
        error.response?.data?.detail ||
        'Could not start payment. Please try again.'
      )
    } finally {
      setBookingLoading(false)
    }
  }

  const handlePayNow = async (booking) => {
    if (!localStorage.getItem('eventify_token')) {
      setBookingMessage('Please login to continue.')
      return
    }

    try {
      setBookingLoading(true)
      setBookingMessage('')

      if (!window.Razorpay) {
        const loaded = await new Promise((resolve) => {
          const script = document.createElement('script')
          script.src = 'https://checkout.razorpay.com/v1/checkout.js'
          script.onload = () => resolve(true)
          script.onerror = () => resolve(false)
          document.body.appendChild(script)
        })

        if (!loaded) {
          throw new Error('Unable to load Razorpay checkout.')
        }
      }

      const orderResponse = await api.post(
        `/api/payments/${booking.payment_id}/create-order`
      )

      const order = orderResponse.data

      const options = {
        key: order.key_id,
        amount: order.amount,
        currency: order.currency,
        order_id: order.order_id,
        name: 'Eventify',
        description: `Booking #${booking.id}`,
        prefill: {
          email: localStorage.getItem('eventify_email') || '',
        },
        handler: async (response) => {
          try {
            setBookingLoading(true)

            await api.post('/api/payments/verify', {
              razorpay_order_id: response.razorpay_order_id,
              razorpay_payment_id: response.razorpay_payment_id,
              razorpay_signature: response.razorpay_signature,
            })

            const updated = await api.get('/api/bookings/me')
            setMyBookings(updated.data)
            setShowBookings(true)
            setBookingMessage('Payment successful! Your booking is confirmed.')
          } catch (error) {
            setBookingMessage(
              error.response?.data?.detail || 'Payment verification failed.'
            )
          } finally {
            setBookingLoading(false)
          }
        },
        modal: {
          ondismiss: () => {
            setBookingMessage('Payment window closed. Your booking is still pending.')
          },
        },
      }

      const checkout = new window.Razorpay(options)

      checkout.on('payment.failed', (response) => {
        setBookingMessage(
          response.error?.description || 'Payment failed. Please try again.'
        )
      })

      checkout.open()
    } catch (error) {
      setBookingMessage(
        error.response?.data?.detail || error.message || 'Unable to start payment.'
      )
    } finally {
      setBookingLoading(false)
    }
  }


  const scrollToPanel = (id) => {
    window.setTimeout(() => {
      document.getElementById(id)?.scrollIntoView({
        behavior: 'smooth',
        block: 'start',
      })
    }, 100)
  }

  const handleShowBookings = async () => {
    if (!localStorage.getItem('eventify_token')) {
      setAuthMode('login')
      setAuthMessage('Please log in to view your bookings.')
      return
    }

    try {
      const response = await api.get('/api/bookings/me')
      setMyBookings(response.data)
      setShowBookings(true)
      setShowTickets(false)
      setShowAdminDashboard(false)
      setBookingMessage('')
      scrollToPanel('my-bookings')
    } catch (error) {
      setBookingMessage(
        error.response?.data?.detail || 'Could not load bookings.'
      )
    }
  }

  const handleShowTickets = async () => {
    if (!localStorage.getItem('eventify_token')) {
      setAuthMode('login')
      setAuthMessage('Please log in to view your tickets.')
      return
    }

    try {
      const response = await api.get('/api/tickets/my')
      setMyTickets(response.data)
      setShowTickets(true)
      setShowBookings(false)
      setShowAdminDashboard(false)
      setBookingMessage('')
      scrollToPanel('my-tickets')
    } catch (error) {
      setBookingMessage(
        error.response?.data?.detail || 'Could not load tickets.'
      )
    }
  }

  const openAdminDashboard = () => {
    setShowAdminDashboard(true)
    setShowBookings(false)
    setShowTickets(false)
    loadAdminEvents()
    scrollToPanel('admin-dashboard')
  }


  const handleLogout = () => {
    localStorage.removeItem('eventify_token')
    localStorage.removeItem('eventify_email')
    setLoggedInEmail('')
    setIsAdmin(false)
    setShowBookings(false)
    setShowTickets(false)
  }

  const loadAdminEvents = async () => {
    setAdminLoading(true)
    setAdminMessage('')
    try {
      const response = await api.get('/api/events', { params: { include_past: true } })
      setAdminEvents(response.data)
    } catch (error) {
      setAdminMessage(
        error.response?.data?.detail || 'Could not load admin events.'
      )
    } finally {
      setAdminLoading(false)
    }
  }


  const handleSaveAdminEvent = async (e) => {
    e.preventDefault()
    setAdminLoading(true)
    setAdminMessage('')

    try {
      const payload = {
        ...adminEventForm,
        event_date: adminEventForm.event_date,
        total_seats: Number(adminEventForm.total_seats),
        ticket_price: Number(adminEventForm.ticket_price),
      }

      if (editingEventId) {
        await api.put(`/api/events/${editingEventId}`, payload)
        setAdminMessage('Event updated successfully.')
      } else {
        await api.post('/api/events', payload)
        setAdminMessage('Event created successfully.')
      }

      setEditingEventId(null)
      setAdminEventForm({
        event_code: '',
        title: '',
        description: '',
        venue: '',
        category: '',
        event_date: '',
        total_seats: 100,
        ticket_price: 0,
      })

      await loadAdminEvents()
      const publicEvents = await api.get('/api/events/upcoming')
      setEvents(publicEvents.data)
    } catch (error) {
      setAdminMessage(
        error.response?.data?.detail || 'Could not save the event.'
      )
    } finally {
      setAdminLoading(false)
    }
  }

  const handleEditAdminEvent = (event) => {
    setEditingEventId(event.id)
    setAdminEventForm({
      event_code: event.event_code || '',
      title: event.title || '',
      description: event.description || '',
      venue: event.venue || '',
      category: event.category || '',
      event_date: event.event_date
        ? event.event_date.slice(0, 16)
        : '',
      total_seats: event.total_seats || 1,
      ticket_price: event.ticket_price || 0,
    })
    setAdminMessage('Editing event #' + event.id)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const handleDeleteAdminEvent = async (eventId) => {
    if (!window.confirm('Delete this event? This action cannot be undone.')) return

    try {
      await api.delete(`/api/events/${eventId}`)
      setAdminMessage('Event deleted successfully.')
      await loadAdminEvents()
      const publicEvents = await api.get('/api/events/upcoming')
      setEvents(publicEvents.data)
    } catch (error) {
      setAdminMessage(
        error.response?.data?.detail || 'Could not delete the event.'
      )
    }
  }

  const handleAddEventSeats = async (eventId) => {
    const seats = window.prompt('How many seats would you like to add?')
    if (!seats || !Number.isInteger(Number(seats)) || Number(seats) <= 0) return

    try {
      await api.post(`/api/events/${eventId}/add-seats`, {
        seats: Number(seats),
      })
      setAdminMessage('Seats added successfully.')
      await loadAdminEvents()
      const publicEvents = await api.get('/api/events/upcoming')
      setEvents(publicEvents.data)
    } catch (error) {
      setAdminMessage(
        error.response?.data?.detail || 'Could not add seats.'
      )
    }
  }

  const handleVerifyAdminTicket = async (e) => {
    e.preventDefault()
    try {
      const response = await api.post('/api/tickets/verify', {
        ticket_code: verifyTicketCode,
      })
      setAdminMessage(response.data.message || 'Ticket verified successfully.')
      setVerifyTicketCode('')
    } catch (error) {
      setAdminMessage(
        error.response?.data?.detail || 'Ticket verification failed.'
      )
    }
  }

  const categories = [
    'All',
    ...new Set(events.map((event) => event.category).filter(Boolean))
  ]

  const filteredEvents = events.filter((event) => {
    const matchesSearch =
      event.title.toLowerCase().includes(search.toLowerCase()) ||
      event.venue.toLowerCase().includes(search.toLowerCase())

    const matchesCategory =
      category === 'All' || event.category === category

    return matchesSearch && matchesCategory
  })

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <nav className="sticky top-0 z-50 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <a href="#" className="flex items-center gap-2 text-2xl font-black tracking-tight">
            <span className="rounded-xl bg-violet-600 p-2 text-white">
              <Ticket size={22} />
            </span>
            Eventify<span className="text-violet-600">.</span>
          </a>

          <div className="hidden items-center gap-8 text-sm font-semibold text-slate-600 md:flex">
            <a href="#events" className="hover:text-violet-600">Explore Events</a>
            <a href="#about" className="hover:text-violet-600">About</a>
            <a href="#footer" className="hover:text-violet-600">Contact</a>
          </div>

          <div className="hidden gap-3 md:flex items-center">
            {loggedInEmail && (
              <>
                {isAdmin && (
                  <button
                    onClick={() => {
                      openAdminDashboard()
                    }}
                    className="rounded-xl bg-violet-600 px-4 py-2.5 font-semibold text-white hover:bg-violet-700"
                  >
                    Admin Dashboard
                  </button>
                )}
                <button onClick={handleShowBookings} className="rounded-xl px-4 py-2.5 font-semibold text-violet-700 hover:bg-violet-50">
                  My Bookings
                </button>
                <button onClick={handleShowTickets} className="rounded-xl px-4 py-2.5 font-semibold text-violet-700 hover:bg-violet-50">
                  My Tickets
                </button>
              </>
            )}
            {loggedInEmail ? (
              <>
                <span className="text-sm text-slate-600">{loggedInEmail}</span>
                <button onClick={handleLogout} className="rounded-xl bg-slate-100 px-5 py-2.5 font-semibold text-slate-700 hover:bg-slate-200">
                  Logout
                </button>
              </>
            ) : (
              <>
                <button onClick={() => { setAuthMode('login'); setAuthMessage('') }} className="rounded-xl px-5 py-2.5 font-semibold text-slate-700 hover:bg-slate-100">
                  Login
                </button>
                <button onClick={() => { setAuthMode('register'); setAuthMessage('') }} className="rounded-xl bg-violet-600 px-5 py-2.5 font-semibold text-white shadow-lg shadow-violet-200 hover:bg-violet-700">
                  Get Started
                </button>
              </>
            )}
          </div>

          <button
            className="md:hidden"
            onClick={() => setMobileMenu(!mobileMenu)}
            aria-label="Toggle navigation"
          >
            {mobileMenu ? <X /> : <Menu />}
          </button>
        </div>

                {mobileMenu && (
          <div className="flex flex-col gap-4 border-t px-6 py-4 md:hidden">
            <a href="#events" onClick={() => setMobileMenu(false)}>Explore Events</a>
            <a href="#about" onClick={() => setMobileMenu(false)}>About</a>
            <a href="#footer" onClick={() => setMobileMenu(false)}>Contact</a>

            {loggedInEmail ? (
              <>
                <button
                  onClick={() => {
                    setMobileMenu(false)
                    handleShowBookings()
                  }}
                  className="rounded-xl border px-4 py-2"
                >
                  My Bookings
                </button>

                <button
                  onClick={() => {
                    setMobileMenu(false)
                    handleShowTickets()
                  }}
                  className="rounded-xl border px-4 py-2"
                >
                  My Tickets
                </button>

                {isAdmin && (
                  <button
                    onClick={() => {
                      setMobileMenu(false)
                      openAdminDashboard()
                    }}
                    className="rounded-xl border px-4 py-2"
                  >
                    Admin Dashboard
                  </button>
                )}

                <button
                  onClick={() => {
                    setMobileMenu(false)
                    handleLogout()
                  }}
                  className="rounded-xl bg-violet-600 px-4 py-2 text-white"
                >
                  Logout
                </button>
              </>
            ) : (
              <>
                <button
                  onClick={() => {
                    setAuthMode('login')
                    setAuthMessage('')
                    setMobileMenu(false)
                  }}
                  className="rounded-xl border px-4 py-2"
                >
                  Login
                </button>

                <button
                  onClick={() => {
                    setAuthMode('register')
                    setAuthMessage('')
                    setMobileMenu(false)
                  }}
                  className="rounded-xl bg-violet-600 px-4 py-2 text-white"
                >
                  Register
                </button>
              </>
            )}
          </div>
        )}
      </nav>

      <main>
        <section className="relative overflow-hidden bg-slate-950">
          <div className="absolute -right-32 -top-32 h-96 w-96 rounded-full bg-violet-600/30 blur-3xl" />
          <div className="absolute -bottom-40 left-1/4 h-96 w-96 rounded-full bg-indigo-500/20 blur-3xl" />

          <div className="relative mx-auto grid max-w-7xl items-center gap-12 px-6 py-24 md:grid-cols-2 md:py-32">
            <div>
              <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-violet-400/30 bg-violet-400/10 px-4 py-2 text-sm font-medium text-violet-200">
                <Sparkles size={16} />
                Discover experiences that matter
              </div>

              <h1 className="max-w-2xl text-5xl font-black leading-tight tracking-tight text-white md:text-7xl">
                Make every moment
                <span className="block text-violet-400">an event.</span>
              </h1>

              <p className="mt-6 max-w-lg text-lg leading-8 text-slate-300">
                Discover amazing events, connect with people, and book your
                next unforgettable experience — all in one place.
              </p>

              <a
                href="#events"
                className="mt-9 inline-flex items-center gap-3 rounded-xl bg-violet-600 px-7 py-4 font-bold text-white shadow-xl shadow-violet-950/40 transition hover:-translate-y-1 hover:bg-violet-500"
              >
                Explore Events <ArrowRight size={19} />
              </a>

              <div className="mt-12 flex gap-10">
                <div>
                  <p className="text-3xl font-black text-white">500+</p>
                  <p className="mt-1 text-sm text-slate-400">Events</p>
                </div>
                <div>
                  <p className="text-3xl font-black text-white">10K+</p>
                  <p className="mt-1 text-sm text-slate-400">Attendees</p>
                </div>
                <div>
                  <p className="text-3xl font-black text-white">50+</p>
                  <p className="mt-1 text-sm text-slate-400">Cities</p>
                </div>
              </div>
            </div>

            <div className="relative mx-auto w-full max-w-md">
              <div className="absolute -inset-4 rounded-[2rem] bg-gradient-to-br from-violet-500/30 to-indigo-500/20 blur-2xl" />
              <div className="relative rotate-2 rounded-3xl border border-white/10 bg-white/10 p-4 shadow-2xl backdrop-blur">
                <div className="rounded-2xl bg-gradient-to-br from-violet-600 via-indigo-600 to-blue-700 p-8 text-white">
                  <div className="flex items-center justify-between">
                    <span className="rounded-full bg-white/20 px-3 py-1 text-xs font-bold uppercase tracking-widest">
                      Featured event
                    </span>
                    <Sparkles />
                  </div>
                  <div className="py-12 text-center">
                    <div className="text-7xl">🎤</div>
                    <h2 className="mt-6 text-3xl font-black">The Next Big Thing</h2>
                    <p className="mt-2 text-violet-100">Ideas. Innovation. Inspiration.</p>
                  </div>
                  <div className="flex justify-between border-t border-white/20 pt-5 text-sm">
                    <span>December 20, 2026</span>
                    <span className="font-bold">Bengaluru</span>
                  </div>
                </div>
              </div>
              <div className="absolute -bottom-8 -left-8 rounded-2xl bg-white p-4 shadow-xl">
                <p className="text-xs font-semibold text-slate-500">Your next experience</p>
                <p className="mt-1 font-black text-violet-700">Starts here ✨</p>
              </div>
            </div>
          </div>
        </section>

        <section id="events" className="mx-auto max-w-7xl px-6 py-20">
          <div className="flex flex-col justify-between gap-5 md:flex-row md:items-end">
            <div>
              <p className="font-bold uppercase tracking-widest text-violet-600">Find your experience</p>
              <h2 className="mt-3 text-4xl font-black tracking-tight md:text-5xl">
                Upcoming events
              </h2>
              <p className="mt-3 text-slate-500">Discover what's happening around you.</p>
            </div>

            <div className="flex w-full items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 md:max-w-sm">
              <Search className="text-slate-400" size={20} />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search events or venues..."
                className="w-full bg-transparent text-sm outline-none"
              />
            </div>
          </div>

          <div className="mt-8 flex flex-wrap gap-3">
            {categories.map((item) => (
              <button
                key={item}
                onClick={() => setCategory(item)}
                className={`rounded-full px-5 py-2.5 text-sm font-bold transition ${
                  category === item
                    ? 'bg-violet-600 text-white shadow-lg shadow-violet-200'
                    : 'border border-slate-200 bg-white text-slate-600 hover:border-violet-300 hover:text-violet-600'
                }`}
              >
                {item}
              </button>
            ))}
          </div>

          {loading && (
            <p className="mt-10 text-center text-slate-500">Loading events...</p>
          )}

          {apiError && (
            <p className="mt-10 text-center text-red-600">{apiError}</p>
          )}

          <div className="mt-10 grid gap-7 md:grid-cols-2 lg:grid-cols-3">
            {filteredEvents.map((event) => (
              <article
                key={event.id}
                className="group overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-sm transition hover:-translate-y-2 hover:shadow-xl"
              >
                <div className={`relative flex h-48 items-center justify-center bg-gradient-to-br from-violet-600 to-indigo-500`}>
                  <span className="text-7xl transition group-hover:scale-110">{event.icon}</span>
                  <span className="absolute left-5 top-5 rounded-full bg-white/20 px-3 py-1 text-xs font-bold text-white backdrop-blur">
                    {event.category}
                  </span>
                </div>

                <div className="p-6">
                  <h3 className="text-xl font-black">{event.title}</h3>
                  <div className="mt-4 space-y-3 text-sm text-slate-500">
                    <p className="flex items-center gap-2">
                      <CalendarDays size={17} className="text-violet-600" />
                      {new Date(event.event_date).toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })}
                    </p>
                    <p className="flex items-center gap-2">
                      <MapPin size={17} className="text-violet-600" />
                      {event.venue}
                    </p>
                    <p className="flex items-center gap-2">
                      <Clock size={17} className="text-violet-600" />
                      {event.available_seats} seats available
                    </p>
                  </div>

                  <div className="mt-6 flex items-center justify-between border-t border-slate-100 pt-5">
                    <div>
                      <p className="text-xs text-slate-400">Starting from</p>
                      <p className="text-2xl font-black">₹{event.ticket_price}</p>
                    </div>
                    <button
                      onClick={() => handleBookNow(event)}
                      disabled={
                        bookingLoading ||
                        event.available_seats <= 0 ||
                        new Date(event.event_date) <= new Date()
                      }
                      className="rounded-xl bg-violet-600 px-5 py-3 text-sm font-bold text-white transition hover:bg-violet-700 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {bookingLoading
                        ? 'Please wait...'
                        : event.available_seats <= 0
                          ? 'Sold out'
                          : new Date(event.event_date) <= new Date()
                            ? 'Event ended'
                            : 'Book now'}
                      <ArrowRight className="ml-1 inline" size={16} />
                    </button>
                  </div>
                </div>
              </article>
            ))}
          </div>

          {!loading && !apiError && filteredEvents.length === 0 && (
            <div className="py-16 text-center text-slate-500">
              No events found. Try another search.
            </div>
          )}
        </section>


        {bookingMessage && (
          <div className="mx-auto my-6 max-w-5xl rounded-xl bg-violet-50 p-4 text-center font-semibold text-violet-800">
            {bookingMessage}
          </div>
        )}

        {showBookings && (
          <section id="my-bookings" className="mx-auto max-w-5xl scroll-mt-24 px-6 py-12">
            <div className="flex items-center justify-between">
              <h2 className="text-3xl font-black">My Bookings</h2>
              <button onClick={() => setShowBookings(false)} className="rounded-lg border px-4 py-2">
                Close
              </button>
            </div>
            {myBookings.length === 0 ? (
              <p className="mt-6 text-slate-500">You have no bookings yet.</p>
            ) : (
              <div className="mt-6 space-y-4">
                {myBookings.map((booking) => (
                  <div key={booking.id} className="rounded-xl border bg-white p-5 shadow-sm">
                    <p className="font-bold">Booking #{booking.id}</p>
                    <p className="mt-2 text-sm text-slate-600">
                      Event ID: {booking.event_id} · Tickets: {booking.quantity}
                    </p>
                    <p className="mt-1 text-sm text-slate-600">
                      Total: ₹{booking.total_price} · Status: {booking.status}
                    </p>
                    <p className="mt-1 text-sm text-slate-600">
                      Payment: {booking.payment_status || 'pending'}
                    </p>
                    {booking.status === 'pending' && booking.payment_id && (
                      <button
                        onClick={() => handlePayNow(booking)}
                        disabled={bookingLoading}
                        className="mt-4 rounded-xl bg-violet-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-violet-700 disabled:opacity-60"
                      >
                        Pay Now · ₹{booking.total_price}
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {showTickets && (
          <section id="my-tickets" className="mx-auto max-w-5xl scroll-mt-24 px-6 py-12">
            <div className="flex items-center justify-between">
              <h2 className="text-3xl font-black">My Tickets</h2>
              <button
                onClick={() => setShowTickets(false)}
                className="rounded-lg border px-4 py-2"
              >
                Close
              </button>
            </div>

            {myTickets.length === 0 ? (
              <p className="mt-6 text-slate-500">
                You have no confirmed tickets yet.
              </p>
            ) : (
              <div className="mt-6 grid gap-6 sm:grid-cols-2">
                {myTickets.map((ticket) => (
                  <div
                    key={ticket.ticket_id}
                    className="rounded-2xl border bg-white p-6 shadow-sm"
                  >
                    <p className="font-bold text-lg">
                      Ticket #{ticket.ticket_id}
                    </p>
                    <p className="mt-1 text-sm text-slate-600">
                      Booking #{ticket.booking_id}
                    </p>
                    <div className="my-5 flex justify-center">
                      <img
                        src={`data:image/png;base64,${ticket.qr_code_data}`}
                        alt={`QR code for ticket ${ticket.ticket_id}`}
                        className="h-48 w-48 rounded-lg border p-2"
                      />
                    </div>
                    <p className="break-all text-xs text-slate-500">
                      Ticket code: {ticket.ticket_code}
                    </p>
                    <p className={`mt-3 font-bold ${
                      ticket.is_used ? 'text-slate-500' : 'text-green-600'
                    }`}>
                      {ticket.is_used ? 'Used' : 'Valid - Not Used'}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {showAdminDashboard && isAdmin && (
          <section className="mx-auto max-w-7xl px-6 py-12" id="admin-dashboard">
            <div className="mb-8 flex flex-wrap items-center justify-between gap-4">
              <div>
                <p className="font-bold text-violet-600">EVENTIFY ADMIN</p>
                <h2 className="mt-1 text-3xl font-black">Admin Dashboard</h2>
                <p className="mt-2 text-slate-500">Manage events, seats and ticket verification.</p>
              </div>
              <button
                onClick={() => setShowAdminDashboard(false)}
                className="rounded-xl border px-5 py-2.5 font-semibold hover:bg-slate-100"
              >
                Close Dashboard
              </button>
            </div>

            {adminMessage && (
              <p className="mb-6 rounded-xl bg-violet-50 p-4 font-semibold text-violet-800">
                {adminMessage}
              </p>
            )}

            <div className="mb-10 grid gap-8 lg:grid-cols-2">
              <div className="rounded-2xl border bg-white p-6 shadow-sm">
                <h3 className="mb-5 text-xl font-black">
                  {editingEventId ? 'Update Event' : 'Create New Event'}
                </h3>

                <form onSubmit={handleSaveAdminEvent} className="space-y-4">
                  {[
                    ['event_code', 'Event Code', 'EVT1002'],
                    ['title', 'Event Title', 'Technology Conference'],
                    ['venue', 'Venue', 'Bengaluru'],
                    ['category', 'Category', 'Technology'],
                  ].map(([field, label, placeholder]) => (
                    <div key={field}>
                      <label className="mb-1 block text-sm font-semibold">{label}</label>
                      <input
                        required
                        value={adminEventForm[field]}
                        onChange={(e) => setAdminEventForm({
                          ...adminEventForm,
                          [field]: e.target.value,
                        })}
                        placeholder={placeholder}
                        className="w-full rounded-xl border px-4 py-3 outline-none focus:border-violet-600"
                      />
                    </div>
                  ))}

                  <div>
                    <label className="mb-1 block text-sm font-semibold">Description</label>
                    <textarea
                      value={adminEventForm.description}
                      onChange={(e) => setAdminEventForm({
                        ...adminEventForm,
                        description: e.target.value,
                      })}
                      className="w-full rounded-xl border px-4 py-3 outline-none focus:border-violet-600"
                      rows={3}
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-sm font-semibold">Event Date and Time</label>
                    <input
                      type="datetime-local"
                      required
                      value={adminEventForm.event_date}
                      onChange={(e) => setAdminEventForm({
                        ...adminEventForm,
                        event_date: e.target.value,
                      })}
                      className="w-full rounded-xl border px-4 py-3"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="mb-1 block text-sm font-semibold">Total Seats</label>
                      <input
                        type="number"
                        min="1"
                        required
                        value={adminEventForm.total_seats}
                        onChange={(e) => setAdminEventForm({
                          ...adminEventForm,
                          total_seats: e.target.value,
                        })}
                        className="w-full rounded-xl border px-4 py-3"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-semibold">Ticket Price (₹)</label>
                      <input
                        type="number"
                        min="0"
                        step="0.01"
                        required
                        value={adminEventForm.ticket_price}
                        onChange={(e) => setAdminEventForm({
                          ...adminEventForm,
                          ticket_price: e.target.value,
                        })}
                        className="w-full rounded-xl border px-4 py-3"
                      />
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-3">
                    <button
                      type="submit"
                      disabled={adminLoading}
                      className="rounded-xl bg-violet-600 px-6 py-3 font-bold text-white hover:bg-violet-700 disabled:opacity-60"
                    >
                      {adminLoading ? 'Saving...' : editingEventId ? 'Update Event' : 'Create Event'}
                    </button>
                    {editingEventId && (
                      <button
                        type="button"
                        onClick={() => {
                          setEditingEventId(null)
                          setAdminEventForm({
                            event_code: '',
                            title: '',
                            description: '',
                            venue: '',
                            category: '',
                            event_date: '',
                            total_seats: 100,
                            ticket_price: 0,
                          })
                          setAdminMessage('')
                        }}
                        className="rounded-xl border px-5 py-3 font-semibold"
                      >
                        Cancel Edit
                      </button>
                    )}
                  </div>
                </form>
              </div>

              <div className="rounded-2xl border bg-white p-6 shadow-sm">
                <h3 className="mb-2 text-xl font-black">Verify Ticket</h3>
                <p className="mb-5 text-sm text-slate-500">
                  Enter a ticket code to validate it at the event entrance.
                </p>
                <form onSubmit={handleVerifyAdminTicket} className="space-y-4">
                  <input
                    required
                    value={verifyTicketCode}
                    onChange={(e) => setVerifyTicketCode(e.target.value)}
                    placeholder="Enter ticket code"
                    className="w-full rounded-xl border px-4 py-3"
                  />
                  <button
                    type="submit"
                    className="rounded-xl bg-slate-900 px-6 py-3 font-bold text-white hover:bg-slate-800"
                  >
                    Verify Ticket
                  </button>
                </form>
              </div>
            </div>

            <div className="rounded-2xl border bg-white p-6 shadow-sm">
              <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
                <h3 className="text-xl font-black">Manage Events</h3>
                <button
                  onClick={loadAdminEvents}
                  disabled={adminLoading}
                  className="rounded-xl border px-4 py-2 font-semibold hover:bg-slate-50"
                >
                  Refresh Events
                </button>
              </div>

              {adminLoading && adminEvents.length === 0 ? (
                <p className="text-slate-500">Loading events...</p>
              ) : adminEvents.length === 0 ? (
                <p className="text-slate-500">No events found.</p>
              ) : (
                <div className="space-y-4">
                  {adminEvents.map((event) => (
                    <div key={event.id} className="rounded-xl border p-5">
                      <div className="flex flex-wrap items-start justify-between gap-4">
                        <div>
                          <h4 className="text-lg font-bold">{event.title}</h4>
                          <p className="mt-1 text-sm text-slate-500">
                            {event.event_code} · {event.venue} · {event.category}
                          </p>
                          <p className="mt-1 text-sm text-slate-600">
                            Seats: {event.available_seats} / {event.total_seats} · Ticket price: ₹{event.ticket_price}
                          </p>
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <button
                            onClick={() => handleEditAdminEvent(event)}
                            className="rounded-lg bg-violet-50 px-4 py-2 text-sm font-semibold text-violet-700"
                          >
                            Edit
                          </button>
                          <button
                            onClick={() => handleAddEventSeats(event.id)}
                            className="rounded-lg bg-blue-50 px-4 py-2 text-sm font-semibold text-blue-700"
                          >
                            Add Seats
                          </button>
                          <button
                            onClick={() => handleDeleteAdminEvent(event.id)}
                            className="rounded-lg bg-red-50 px-4 py-2 text-sm font-semibold text-red-700"
                          >
                            Delete
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        )}


        <section id="about" className="bg-violet-50 px-6 py-20">
          <div className="mx-auto max-w-6xl">
            <div className="text-center">
              <p className="font-bold uppercase tracking-widest text-violet-600">
                About Eventify
              </p>
              <h2 className="mt-3 text-3xl font-black text-slate-900 md:text-5xl">
                Making Every Event Memorable
              </h2>
              <p className="mx-auto mt-5 max-w-3xl text-lg leading-8 text-slate-600">
                Eventify is an event ticket booking platform that makes
                discovering events and reserving tickets simple and convenient.
                Explore exciting experiences, book your seats, and manage your
                tickets from one place.
              </p>
            </div>

            <div className="mt-14 grid gap-6 md:grid-cols-3">
              <div className="rounded-2xl bg-white p-8 shadow-sm">
                <div className="text-4xl">🎫</div>
                <h3 className="mt-5 text-xl font-bold text-slate-900">
                  Easy Booking
                </h3>
                <p className="mt-3 leading-7 text-slate-600">
                  Browse upcoming events, select your seats, and reserve
                  tickets with ease.
                </p>
              </div>

              <div className="rounded-2xl bg-white p-8 shadow-sm">
                <div className="text-4xl">🔒</div>
                <h3 className="mt-5 text-xl font-bold text-slate-900">
                  Secure Payments
                </h3>
                <p className="mt-3 leading-7 text-slate-600">
                  Complete your ticket payment through the integrated
                  payment workflow.
                </p>
              </div>

              <div className="rounded-2xl bg-white p-8 shadow-sm">
                <div className="text-4xl">📱</div>
                <h3 className="mt-5 text-xl font-bold text-slate-900">
                  Manage Tickets
                </h3>
                <p className="mt-3 leading-7 text-slate-600">
                  View your bookings, access your tickets, and keep your
                  event details organized.
                </p>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer id="footer" className="bg-slate-950 px-6 py-14 text-slate-300">
        <div className="mx-auto grid max-w-6xl gap-10 md:grid-cols-3">
          <div>
            <p className="text-3xl font-black text-white">
              Eventify<span className="text-violet-400">.</span>
            </p>
            <p className="mt-4 max-w-sm leading-7 text-slate-400">
              Discover exciting experiences, book your tickets, and make
              every moment count.
            </p>
          </div>

          <div>
            <h3 className="text-lg font-bold text-white">Quick Links</h3>
            <div className="mt-4 flex flex-col gap-3">
              <a href="#events" className="hover:text-violet-400">Explore Events</a>
              <a href="#about" className="hover:text-violet-400">About Us</a>
              <a href="#footer" className="hover:text-violet-400">Contact</a>
            </div>
          </div>

          <div>
            <h3 className="text-lg font-bold text-white">Need Help?</h3>
            <p className="mt-4 leading-7 text-slate-400">
              For booking assistance, check My Bookings. For ticket details,
              visit My Tickets after logging in.
            </p>
            <p className="mt-3 text-sm text-violet-300">
              We're here to make your event experience easier.
            </p>
          </div>
        </div>

        <div className="mx-auto mt-12 max-w-6xl border-t border-slate-800 pt-6 text-center text-sm text-slate-500">
          © 2026 Eventify. All rights reserved.
          <p className="mt-2">Discover. Book. Experience.</p>
        </div>
      </footer>


      {authMode && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-950/70 px-4">
          <div className="w-full max-w-md rounded-3xl bg-white p-8 shadow-2xl">
            <div className="mb-6 flex items-center justify-between">
              <h2 className="text-2xl font-black text-slate-900">
                {authMode === 'login' ? 'Welcome Back' : 'Create Your Account'}
              </h2>
              <button onClick={() => setAuthMode('')} className="text-2xl text-slate-500" aria-label="Close">
                ×
              </button>
            </div>

            <form onSubmit={handleAuth} className="space-y-4">
              <div>
                <label className="mb-2 block text-sm font-semibold">Email</label>
                <input
                  type="email"
                  required
                  value={authEmail}
                  onChange={(e) => setAuthEmail(e.target.value)}
                  placeholder="Enter your email"
                  className="w-full rounded-xl border border-slate-300 px-4 py-3 outline-none focus:border-violet-600"
                />
              </div>

              <div>
                <label className="mb-2 block text-sm font-semibold">Password</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={authPassword}
                  onChange={(e) => setAuthPassword(e.target.value)}
                  placeholder="Enter your password"
                  className="w-full rounded-xl border border-slate-300 px-4 py-3 outline-none focus:border-violet-600"
                />
              </div>

              {authMessage && (
                <p className="rounded-lg bg-violet-50 p-3 text-sm text-violet-800">
                  {authMessage}
                </p>
              )}

              <button
                type="submit"
                disabled={authLoading}
                className="w-full rounded-xl bg-violet-600 px-5 py-3 font-bold text-white hover:bg-violet-700 disabled:opacity-60"
              >
                {authLoading ? 'Please wait...' : authMode === 'login' ? 'Login' : 'Register'}
              </button>
            </form>

            <p className="mt-5 text-center text-sm text-slate-600">
              {authMode === 'login' ? "Don't have an account?" : 'Already have an account?'}
              <button
                onClick={() => { setAuthMode(authMode === 'login' ? 'register' : 'login'); setAuthMessage('') }}
                className="ml-2 font-bold text-violet-600"
              >
                {authMode === 'login' ? 'Register' : 'Login'}
              </button>
            </p>
          </div>
        </div>
      )}

    </div>
  )
}
