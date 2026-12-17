# PaperTrail
Real-time shipment tracker for "The Dunder Mifflin Supply Chain Disaster" (Path 4).

## Run
Open `index.html` in a browser (internet needed for the map).

## Working now
- Ordering, live tracking on a map, delivery history
- Disruptions that hit every shipment using a road
- Rule-based rerouting agent (Dijkstra) and assistant
- Arrival forecast from 500 simulated runs
- Hash-chained event ledger, guided order walkthrough

## Simulated or planned
Truck positions are simulated (1.5 s = 1 hour). Data is saved in this browser only.
Next: shared cloud database, LLM-powered agent.
