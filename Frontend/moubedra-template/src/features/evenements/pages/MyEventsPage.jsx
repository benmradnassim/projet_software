import EventsPage from "./EventsPage";

export default function MyEventsPage() {
  return <EventsPage defaultTab="organisateur" crumbs={["Mes actions", "Mes événements"]} />;
}
