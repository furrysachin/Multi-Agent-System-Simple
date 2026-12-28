import { useEffect, useState } from "react";
import { ArrowUp, CalendarDays, Plane, TrainFront, Hotel, Utensils, Star, Wallet, Sparkles, Plus, LoaderCircle, AlertCircle, ExternalLink, Users, BedDouble } from "lucide-react";

const API = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";
const future = new Date(); future.setDate(future.getDate() + 14);
const defaultDate = future.toISOString().slice(0, 10);
const money = (value, currency = "INR") => value == null ? "Not available" : new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 0 }).format(value);
const duration = (minutes) => minutes == null ? "Duration unavailable" : Math.floor(minutes / 60) + "h " + (minutes % 60) + "m";

const THREADS_KEY = "yatraai.threads.v1";
const welcome = [{ role: "assistant", text: "Where would you like to go? Tell me your route, dates, group size, rooms and preferences in one message. I’ll ask only for details that are missing." }];
function makeThread() { return { id: crypto.randomUUID(), title: "New trip", chat: welcome, result: null, pendingFood: false }; }
function loadThreads() {
  try { const value = JSON.parse(localStorage.getItem(THREADS_KEY) || "[]"); return Array.isArray(value) && value.length ? value : [makeThread()]; }
  catch { return [makeThread()]; }
}
export default function App() {
  const [threads, setThreads] = useState(loadThreads);
  const [activeId, setActiveId] = useState(null);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const active = threads.find((thread) => thread.id === activeId) || threads[0];
  const updateActive = (patch) => setThreads((items) => items.map((thread) => thread.id === activeId ? { ...thread, ...patch } : thread));
  useEffect(() => { localStorage.setItem(THREADS_KEY, JSON.stringify(threads)); }, [threads]);
  useEffect(() => { if (!threads.some((thread) => thread.id === activeId) && threads[0]) setActiveId(threads[0].id); }, [threads, activeId]);
  function newChat() {
    const thread = makeThread();
    setThreads((items) => [thread, ...items]); setActiveId(thread.id); setMessage(""); setError("");
  }
  async function submit(event) {
    if (event) event.preventDefault();
    const prompt = message.trim();
    if (!prompt || loading || !active) return;
    const nextChat = [...active.chat, { role: "user", text: prompt }];
    updateActive({ chat: nextChat, context: active.pendingFood ? active.context : [active.context, prompt].filter(Boolean).join(". "), title: active.title === "New trip" ? prompt.slice(0, 34) : active.title });
    setMessage(""); setLoading(true); setError("");
    try {
      let endpoint = "/api/trips/chat";
      let payload = { message: [active.context, prompt].filter(Boolean).join(". ") };
      if (active.pendingFood && active.result) {
        endpoint = "/api/trips/food";
        payload = { destination: active.result.request.destination, preference: prompt };
      }
      const response = await fetch(API + endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "Request failed (" + response.status + ")");
      if (endpoint.endsWith("/food")) {
        if (data.status === "success" || data.status === "no_results") {
          updateActive({ result: { ...active.result, food: data }, pendingFood: false,
            chat: [...nextChat, { role: "assistant", text: data.restaurants?.length ? "Here are food places matching your preference. I’ve included the details supplied by the search provider." : "I couldn’t find verified matching restaurants for that preference. You can try another food preference." }] });
        } else throw new Error(data.warnings?.[0] || "Food search failed.");
      } else if (data.status === "needs_details") {
        updateActive({ chat: [...nextChat, { role: "assistant", text: data.message }] });
      } else {
        updateActive({ result: data, pendingFood: true, chat: [...nextChat,
          { role: "assistant", text: "Research complete for " + data.request.origin + " → " + data.request.destination + ". I’ve compared transport and stays. Would you also like restaurant recommendations? Tell me vegetarian, non-vegetarian or both (you can also say no)." }] });
      }
    } catch (err) {
      setError(err.message || "Could not connect to the travel planner API.");
      updateActive({ chat: [...nextChat, { role: "assistant", text: "I couldn’t complete that request. Check the API server and provider configuration, then try again." }] });
    } finally { setLoading(false); }
  }
  return <div className="app-shell">
    <aside className="sidebar">
      <div className="side-brand"><span className="brand-icon"><Sparkles size={18}/></span><span>Yatra<span className="brand-accent">AI</span></span></div>
      <button className="new-chat" onClick={newChat}><Plus size={17}/> New chat</button>
      <div className="side-label">CHAT HISTORY</div>
      <div className="thread-list">{threads.map((thread) => <button key={thread.id} className={"thread-item " + (thread.id === active?.id ? "active" : "")} onClick={() => { setActiveId(thread.id); setError(""); }}>{thread.title}</button>)}</div>
      <div className="side-note">Search-only planning. No bookings or payments.</div>
      <div className="side-bottom"><span className="status-dot"/> Multi-agent workflow <span className="side-version">v2</span></div>
    </aside>
    <main className="main-panel">
      <header className="topbar"><div className="mobile-brand"><Sparkles size={17}/> YatraAI <button className="mobile-new-chat" onClick={newChat} aria-label="New chat"><Plus size={16}/></button></div><span className="topbar-title">{active?.title === "New trip" ? "AI Travel Planner" : active?.title}</span><span className="topbar-status"><i/> Live research agents</span></header>
      <div className="workspace">
        <section className="conversation">
          {!active?.result && active?.chat.length === 1 && <div className="welcome"><div className="welcome-mark"><Sparkles size={23}/></div><p className="eyebrow">YOUR PERSONAL TRAVEL RESEARCH TEAM</p><h1>Where to next?</h1><p className="welcome-copy">Plan everything through a conversation. No forms, no extra controls.</p></div>}
          <div className="chat-list">{(active?.chat || []).map((item, index) => <div className={"chat-row " + item.role} key={index}><div className="avatar">{item.role === "assistant" ? <Sparkles size={15}/> : "You"}</div><div className="chat-text">{item.text}</div></div>)}</div>
          {loading && <div className="working"><LoaderCircle className="spin" size={17}/> Working on your travel request…</div>}
          {error && <div className="error-banner"><AlertCircle size={17}/>{error}</div>}
          {active?.result && <TripResults result={active.result}/>}
        </section>
        <form className="composer" onSubmit={submit}>
          <textarea value={message} onChange={(e) => setMessage(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(e); } }} placeholder="Message YatraAI… Include dates, travellers, rooms, budget or food preferences." rows={2}/>
          <div className="composer-tools"><span className="composer-hint">Enter to send · Shift + Enter for a new line</span><button className="send-button" type="submit" disabled={loading || !message.trim()} aria-label="Send message"><ArrowUp size={18}/></button></div>
        </form>
        <p className="disclaimer">YatraAI can make mistakes. Prices are search-time quotes or labelled estimates; verify before purchase.</p>
      </div>
    </main>
  </div>;
}

function TripResults({ result }) {
  const { request, flights = {}, trains = {}, hotels = {}, food = {}, budget = {}, warnings = [] } = result;
  const flightRows = flights.flights || [], trainRows = trains.trains || [], hotelRows = hotels.hotels || [], foodRows = food.restaurants || [];
  return <div className="trip-results">
    <div className="trip-heading"><div><span className="eyebrow">YOUR TRIP RESEARCH</span><h2>{request.origin} <span>→</span> {request.destination}</h2><p>{request.days} days · {request.travelers} travellers · {request.departure_date} · {request.travel_class} train class</p></div><span className="result-badge">{result.status}</span></div>
    <section className="budget-section"><div className="section-title"><Wallet size={18}/><h3>Detailed trip budget</h3></div>
      <p className="budget-note">Return ticket aur hotel prices live search results se liye gaye hain. Flight aur train alag-alag options hain.</p>
      <div className="budget-scenarios">
        <BudgetTable title="Flight trip total" data={budget.flight} currency={budget.currency || "INR"}/>
        <BudgetTable title="Train trip total" data={budget.train} currency={budget.currency || "INR"}/>
      </div>
      <p className="budget-note">Food ₹{request.food_budget_per_person_per_day?.toLocaleString("en-IN") || 900} per person/day estimate hai. Local ₹800/day aur sightseeing ₹300/person/day estimates hain. Missing source price ko ₹0 nahi maana gaya.</p>
    </section>
    <ResultSection icon={<Plane size={18}/>} title="Flights" count={flightRows.length} warning={flights.warnings}>{flightRows.map((flight,i)=><article className="result-card" key={i}><div className="result-main"><strong>{(flight.segments || []).map(s=>s.airline+" "+s.flight_number).join(" · ")}</strong><span>{flight.segments?.[0]?.departure_airport} {flight.segments?.[0]?.departure_time} → {flight.segments?.at(-1)?.arrival_airport} {flight.segments?.at(-1)?.arrival_time}</span><small>{duration(flight.total_duration_minutes)} · {flight.stops} stop(s)</small></div><div className="result-price">{money(flight.price,flight.currency)}<small>provider quote for party</small></div></article>)}</ResultSection>
    <ResultSection icon={<Plane size={18}/>} title="Flights · Return" count={(result.flights_return?.flights || []).length} warning={result.flights_return?.warnings}>{(result.flights_return?.flights || []).map((flight,i)=><article className="result-card" key={i}><div className="result-main"><strong>{(flight.segments || []).map(s=>s.airline+" "+s.flight_number).join(" · ")}</strong><span>{flight.segments?.[0]?.departure_airport} {flight.segments?.[0]?.departure_time} → {flight.segments?.at(-1)?.arrival_airport} {flight.segments?.at(-1)?.arrival_time}</span><small>{duration(flight.total_duration_minutes)} · {flight.stops} stop(s)</small></div><div className="result-price">{money(flight.price,flight.currency)}<small>provider quote for party</small></div></article>)}</ResultSection>
    <ResultSection icon={<TrainFront size={18}/>} title="Trains" count={trainRows.length} warning={trains.warnings}>{trainRows.map((train,i)=><article className="result-card" key={i}><div className="result-main"><strong>{train.number} · {train.name}</strong><span>{train.from} {train.departure} → {train.to} {train.arrival}</span><small>{train.duration || "Duration unavailable"} · {train.travel_class || request.travel_class}</small></div><div className="result-price">{money(train.fare)}<small>{train.fare_source || "Fare unavailable"}{train.fare_passengers ? " · " + train.fare_passengers + " passenger quote" : ""}</small></div></article>)}</ResultSection>
    <ResultSection icon={<TrainFront size={18}/>} title="Trains · Return" count={(result.trains_return?.trains || []).length} warning={result.trains_return?.warnings}>{(result.trains_return?.trains || []).map((train,i)=><article className="result-card" key={i}><div className="result-main"><strong>{train.number} · {train.name}</strong><span>{train.from} {train.departure} → {train.to} {train.arrival}</span><small>{train.duration || "Duration unavailable"} · {train.travel_class || request.travel_class}</small></div><div className="result-price">{money(train.fare)}<small>{train.fare_source || "Fare unavailable"}{train.fare_passengers ? " · " + train.fare_passengers + " passenger quote" : ""}</small></div></article>)}</ResultSection>
    <ResultSection icon={<Hotel size={18}/>} title="Hotels" count={hotelRows.length} warning={hotels.warnings}>{hotelRows.map((hotel,i)=><article className="hotel-result" key={i}>{hotel.image_url ? <img src={hotel.image_url} alt={hotel.name} loading="lazy"/> : <div className="hotel-placeholder"><Hotel size={24}/></div>}<div className="hotel-info"><strong>{hotel.name}</strong><span>{hotel.rating != null ? <><Star size={13} fill="currentColor"/> {hotel.rating} · {hotel.reviews ?? 0} reviews</> : "Rating unavailable"}</span><small>{hotel.amenities?.slice(0,4).join(" · ") || "Amenities not supplied"}</small>{hotel.latitude != null && hotel.longitude != null && <a href={"https://www.google.com/maps/search/?api=1&query=" + hotel.latitude + "," + hotel.longitude} target="_blank" rel="noreferrer">View hotel location <ExternalLink size={12}/></a>}{hotel.source_url && <a href={hotel.source_url} target="_blank" rel="noreferrer">View hotel source <ExternalLink size={12}/></a>}</div><div className="result-price">{money(hotel.stay_total ?? (hotel.nightly_price == null ? null : hotel.nightly_price * Math.max(request.days - 1, 0) * request.rooms))}<small>{hotel.stay_total != null ? "stay total" : "estimated stay total"}</small></div></article>)}</ResultSection>
    <ResultSection icon={<Utensils size={18}/>} title={"Local food in " + request.destination} count={foodRows.length} warning={food.warnings}>{foodRows.map((place,i)=><article className="food-result" key={i}>{place.image_url ? <img className="food-photo" src={place.image_url} alt={place.name} loading="lazy"/> : <div className="food-icon"><Utensils size={18}/></div>}<div className="hotel-info"><strong>{place.name}</strong><span>{place.rating != null ? <><Star size={13} fill="currentColor"/> {place.rating} · {place.reviews} reviews</> : "Rating unavailable"} {place.price || ""}</span><small>{place.type || "Local restaurant"} · {place.address || "Address unavailable"}</small><small>{place.description || "Dish details not supplied by the search provider."}</small>{place.maps_url && <a href={place.maps_url} target="_blank" rel="noreferrer">Open map <ExternalLink size={12}/></a>}</div></article>)}</ResultSection>
    {warnings.length>0 && <div className="warnings"><strong>Important notes</strong>{warnings.map((w,i)=><p key={i}>{w}</p>)}</div>}
  </div>;
}

function BudgetTable({title,data,currency}) {
  const items = data?.items || {};
  const missing = data?.missing || [];
  const complete = data?.complete === true;
  const fmt = (value) => value == null ? "Price unavailable" : new Intl.NumberFormat("en-IN", {style:"currency",currency,maximumFractionDigits:0}).format(value);
  return <div className="budget-table-card">
    <h4>{title}</h4>
    <table className="budget-table"><thead><tr><th>Kharcha</th><th>₹</th></tr></thead>
      <tbody>{Object.entries(items).map(([label,value])=><tr key={label}><td>{label}</td><td>{fmt(value)}</td></tr>)}
      <tr><td>Buffer {data?.buffer_percent ?? 10}%</td><td>{fmt(data?.buffer)}</td></tr></tbody>
    </table>
    <div className="budget-total"><span>{complete ? "Total estimated budget" : "Estimated total (incomplete)"}</span><strong>{complete ? fmt(data.known_total) : "At least " + fmt(data?.known_total)}</strong></div>
    {!complete && <p className="budget-missing">Price missing: {missing.join(", ")}</p>}
  </div>;
}
function BudgetCard({title,amount,subtitle}) { return <div className="budget-card"><span>{title}</span><strong>{money(amount)}</strong><small>{subtitle}</small></div>; }
function ResultSection({icon,title,count,warning,children}) { return <section className="result-section"><div className="section-title">{icon}<h3>{title}</h3><span>{count} found</span></div>{count ? <div className="result-list">{children}</div> : <p className="empty-result">No verified results returned. {(warning && warning[0]) || "Check provider setup or try another date."}</p>}</section>; }
