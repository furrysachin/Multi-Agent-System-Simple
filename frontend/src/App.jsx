import { useMemo, useState } from "react";
import { MapContainer, Marker, Popup, TileLayer } from "react-leaflet";
import L from "leaflet";
import {
  ArrowDownUp, ArrowUpRight, BedDouble, CalendarDays, Check, ChevronDown,
  Compass, Filter, Globe2, Map as MapIcon, MapPin, Search, SlidersHorizontal,
  Sparkles, Star, Users, Wallet, X,
} from "lucide-react";

const API = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";
const today = new Date();
const plusDays = (n) => {
  const d = new Date(today);
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
};
const money = (value, currency = "INR") =>
  value == null ? "Price unavailable" : new Intl.NumberFormat("en-IN", {
    style: "currency", currency, maximumFractionDigits: 0,
  }).format(value);

const pin = new L.DivIcon({
  className: "hotel-pin-wrap",
  html: '<span class="hotel-pin"></span>',
  iconSize: [22, 22],
  iconAnchor: [11, 11],
});

function App() {
  const [form, setForm] = useState({
    origin: "Pune", destination: "Goa", country: "India",
    start_date: plusDays(14), end_date: plusDays(16),
    travelers: 2, currency: "INR", limit: 10, max_nightly_price: "",
  });
  const [hotels, setHotels] = useState([]);
  const [warnings, setWarnings] = useState([]);
  const [status, setStatus] = useState("idle");
  const [error, setError] = useState("");
  const [sort, setSort] = useState("recommended");
  const [minRating, setMinRating] = useState("0");
  const [maxPrice, setMaxPrice] = useState("");
  const [view, setView] = useState("list");
  const [filtersOpen, setFiltersOpen] = useState(false);

  const update = (key, value) => setForm((old) => ({ ...old, [key]: value }));

  async function search(event) {
    event.preventDefault();
    setStatus("loading");
    setError("");
    setWarnings([]);
    setHotels([]);
    try {
      const payload = {
        ...form,
        travelers: Number(form.travelers),
        limit: Number(form.limit),
        max_nightly_price: form.max_nightly_price ? Number(form.max_nightly_price) : null,
      };
      const response = await fetch(`${API}/api/hotels/search`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${response.status})`);
      }
      const data = await response.json();
      setHotels(data.hotels || []);
      setWarnings(data.warnings || []);
      if (data.status === "error") throw new Error((data.warnings || ["Hotel search failed"]).join(" "));
      setStatus(data.status === "no_results" ? "empty" : "success");
    } catch (err) {
      setError(err.message || "Unable to connect to the hotel API.");
      setStatus("error");
    }
  }

  const filtered = useMemo(() => {
    const list = hotels.filter((hotel) =>
      (hotel.rating == null || hotel.rating >= Number(minRating)) &&
      (!maxPrice || hotel.nightly_price == null || hotel.nightly_price <= Number(maxPrice))
    );
    if (sort === "price-low") list.sort((a, b) => (a.nightly_price ?? Infinity) - (b.nightly_price ?? Infinity));
    if (sort === "rating") list.sort((a, b) => (b.rating ?? -1) - (a.rating ?? -1));
    return list;
  }, [hotels, minRating, maxPrice, sort]);

  const located = filtered.filter((h) => h.latitude != null && h.longitude != null);
  const center = located.length ? [located[0].latitude, located[0].longitude] : [15.4, 73.8];

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="#"><span className="brand-mark"><BedDouble size={19}/></span> stayscout<span className="brand-dot">.</span></a>
        <div className="topbar-right"><span className="live-dot"/> Live hotel research <span className="topbar-divider"/> <span className="secure-label"><Globe2 size={14}/> India</span></div>
      </header>

      <main>
        <section className="hero">
          <div className="hero-copy">
            <div className="eyebrow"><Sparkles size={14}/> YOUR NEXT STAY STARTS HERE</div>
            <h1>Find a stay worth<br/><em>travelling for.</em></h1>
            <p>Compare real hotel listings, prices and details in one calm place.</p>
            <div className="hero-foot"><span><Check size={14}/> Source-linked results</span><span><Check size={14}/> No booking, no surprises</span></div>
          </div>
          <div className="hero-art" aria-hidden="true">
            <div className="sun-disc"/><div className="hill hill-back"/><div className="hill hill-front"/>
            <div className="art-label"><MapPin size={13}/> Somewhere beautiful</div>
          </div>
        </section>

        <section className="search-panel">
          <div className="panel-heading"><div><span className="section-kicker">PLAN YOUR GETAWAY</span><h2>Where are you headed?</h2></div><span className="step-count">01 <i>/ 01</i></span></div>
          <form onSubmit={search}>
            <div className="search-grid">
              <label className="field destination-field"><span><MapPin size={14}/> FROM</span><input value={form.origin} onChange={(e) => update("origin", e.target.value)} required placeholder="Your city"/></label>
              <label className="field destination-field"><span><Compass size={14}/> DESTINATION</span><input value={form.destination} onChange={(e) => update("destination", e.target.value)} required placeholder="Where to?"/></label>
              <label className="field"><span><Globe2 size={14}/> COUNTRY</span><input value={form.country} onChange={(e) => update("country", e.target.value)} required/></label>
              <label className="field"><span><CalendarDays size={14}/> CHECK IN</span><input type="date" min={plusDays(0)} value={form.start_date} onChange={(e) => update("start_date", e.target.value)} required/></label>
              <label className="field"><span><CalendarDays size={14}/> CHECK OUT</span><input type="date" min={form.start_date} value={form.end_date} onChange={(e) => update("end_date", e.target.value)} required/></label>
              <label className="field"><span><Users size={14}/> TRAVELLERS</span><select value={form.travelers} onChange={(e) => update("travelers", e.target.value)}>{Array.from({length: 10}, (_, i) => <option key={i+1} value={i+1}>{i+1} {i === 0 ? "traveller" : "travellers"}</option>)}</select><ChevronDown className="select-chevron" size={14}/></label>
            </div>
            <div className="search-bottom">
              <label className="budget-field"><Wallet size={15}/><span>Max nightly budget</span><input type="number" min="1" placeholder="Any budget" value={form.max_nightly_price} onChange={(e) => update("max_nightly_price", e.target.value)}/><span>INR</span></label>
              <button className="search-button" type="submit" disabled={status === "loading"}><Search size={17}/>{status === "loading" ? "Searching..." : "Search stays"}<ArrowUpRight size={16}/></button>
            </div>
          </form>
        </section>

        <section className="results-section">
          <div className="results-head">
            <div><span className="section-kicker">THE SHORTLIST</span><h2>{status === "idle" ? "Ready when you are." : status === "loading" ? "Finding your stay..." : `${filtered.length} stays to explore`}</h2><p>{status === "idle" ? "Search a destination to see hotel options." : `${form.destination}, ${form.country} · ${form.start_date} — ${form.end_date}`}</p></div>
            <div className="result-controls">
              <button className={filtersOpen ? "icon-control active" : "icon-control"} onClick={() => setFiltersOpen(!filtersOpen)}><SlidersHorizontal size={16}/> Filters</button>
              <div className="view-toggle"><button className={view === "list" ? "selected" : ""} onClick={() => setView("list")} aria-label="List view"><BedDouble size={16}/></button><button className={view === "map" ? "selected" : ""} onClick={() => setView("map")} aria-label="Map view"><MapIcon size={16}/></button></div>
            </div>
          </div>

          {filtersOpen && <div className="filter-bar"><label>Minimum rating <select value={minRating} onChange={(e) => setMinRating(e.target.value)}><option value="0">Any rating</option><option value="3">3+ stars</option><option value="4">4+ stars</option><option value="4.5">4.5+ stars</option></select></label><label>Max nightly price <input type="number" placeholder="No limit" value={maxPrice} onChange={(e) => setMaxPrice(e.target.value)}/></label><label>Sort by <select value={sort} onChange={(e) => setSort(e.target.value)}><option value="recommended">Recommended</option><option value="price-low">Price: low to high</option><option value="rating">Top rated</option></select></label><button className="clear-button" onClick={() => {setMinRating("0");setMaxPrice("");setSort("recommended");}}>Clear</button></div>}

          {status === "loading" && <div className="loading-state"><span className="loader"/><strong>Checking the best available listings</strong><p>This can take a few moments while the search provider responds.</p></div>}
          {status === "error" && <div className="notice error-notice"><X size={18}/><div><strong>We couldn't complete that search.</strong><p>{error}</p><small>Check that the API is running and your SerpApi key is configured.</small></div></div>}
          {warnings.length > 0 && status !== "loading" && <div className="notice"><Sparkles size={17}/><div>{warnings.map((w, i) => <p key={i}>{w}</p>)}</div></div>}
          {status === "empty" && <div className="empty-state"><Compass size={28}/><h3>No stays found this time.</h3><p>Try changing your dates, destination or nightly budget.</p></div>}
          {status === "idle" && <div className="empty-state idle-state"><div className="idle-icon"><Search size={24}/></div><h3>Your next favourite place is out there.</h3><p>Enter your trip details above and we’ll bring the options together.</p></div>}

          {status === "success" && filtered.length === 0 && <div className="empty-state"><Filter size={25}/><h3>No matches for these filters.</h3><p>Try widening your rating or price range.</p></div>}
          {status === "success" && view === "map" && <div className="map-layout"><div className="map-results">{filtered.map((hotel, i) => <HotelCard key={hotel.name + i} hotel={hotel} currency={form.currency} index={i+1}/>)}</div><div className="map-frame"><MapContainer center={center} zoom={8} scrollWheelZoom={false} style={{height:"100%",width:"100%"}}><TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"/>{located.map((h, i) => <Marker key={h.name+i} position={[h.latitude,h.longitude]} icon={pin}><Popup><strong>{h.name}</strong><br/>{money(h.nightly_price, form.currency)} / night</Popup></Marker>)}</MapContainer></div></div>}
          {status === "success" && view === "list" && <div className="hotel-grid">{filtered.map((hotel, i) => <HotelCard key={hotel.name + i} hotel={hotel} currency={form.currency} index={i+1}/>)}</div>}
          {status === "success" && <p className="results-footnote"><Check size={13}/> Listings are sourced from Google Hotels via SerpApi. Prices and availability may change; confirm details with the provider before making plans.</p>}
        </section>
      </main>
      <footer><a className="brand footer-brand" href="#"><span className="brand-mark"><BedDouble size={16}/></span> stayscout<span className="brand-dot">.</span></a><span>Thoughtful travel starts with better research.</span><span>Powered by SerpApi · OpenStreetMap</span></footer>
    </div>
  );
}

function HotelCard({ hotel, currency, index }) {
  return (
    <article className="hotel-card">
      <div className="hotel-photo">
        {hotel.image_url ? <img src={hotel.image_url} alt={hotel.name} loading="lazy" onError={(e) => {e.currentTarget.style.display="none";}}/> : <div className="photo-fallback"><BedDouble size={30}/><span>HOTEL</span></div>}
        <span className="photo-index">{String(index).padStart(2, "0")}</span>
      </div>
      <div className="hotel-content">
        <div className="hotel-title-row"><div><span className="hotel-type">HOTEL · {hotel.hotel_class ? `${hotel.hotel_class} STAR` : "PROPERTY"}</span><h3>{hotel.name}</h3></div>{hotel.rating != null && <span className="rating"><Star size={14} fill="currentColor"/>{hotel.rating.toFixed(1)}</span>}</div>
        <div className="hotel-meta">{hotel.reviews != null && <span>{hotel.reviews.toLocaleString("en-IN")} reviews</span>}{hotel.latitude != null && <span><MapPin size={12}/> Map location available</span>}</div>
        {hotel.amenities?.length > 0 && <div className="amenities">{hotel.amenities.slice(0, 4).map((a) => <span key={a}>{a}</span>)}</div>}
        <div className="hotel-bottom"><div className="price-block"><strong>{money(hotel.nightly_price, currency)}</strong><span>per night{hotel.stay_total != null ? ` · ${money(hotel.stay_total, currency)} total` : ""}</span></div>{hotel.source_url ? <a className="source-link" href={hotel.source_url} target="_blank" rel="noreferrer">View source <ArrowUpRight size={14}/></a> : <span className="no-source">Source link unavailable</span>}</div>
        {hotel.missing_fields?.length > 0 && <div className="missing-note">Some details were not provided by the source.</div>}
      </div>
    </article>
  );
}

export default App;
