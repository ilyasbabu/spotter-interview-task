"use strict";

const trip = JSON.parse(document.getElementById("trip").textContent);
const mapElement = document.getElementById("map");
const fitButton = document.getElementById("fit");
const cards = Array.from(document.querySelectorAll(".stop"));
const points = trip.geometry.coordinates;
const mobile = window.matchMedia("(max-width: 760px)");
const animate = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
let markers = [];
let overview = () => {};
let showStop = () => {};

function textElement(tag, value, className = "") {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = value;
    return element;
}

function statusMessage(message, retry) {
    const status = document.getElementById("status");
    const label = textElement("span", message);
    if (retry) {
        const button = textElement("button", "Retry");
        button.type = "button";
        button.addEventListener("click", retry);
        label.appendChild(button);
    }
    status.replaceChildren(label);
    status.hidden = !message;
}

function selectStop(index) {
    cards.forEach((card, i) => {
        card.open = i === index;
        markers[i]?.classList.toggle("selected", i === index);
    });
}

function popup(stop) {
    const content = document.createElement("div");
    content.append(
        textElement("strong", stop.city + ", " + stop.state, "popup-title"),
        textElement("div", stop.name),
        textElement("div", stop.address),
        textElement("div", stop.fuel_to_purchase_gallons.toFixed(2) +
            " gal · $" + stop.cost, "popup-cost"),
    );
    return content;
}

function addStreetTiles(map) {
    const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    });
    const failed = new Set();
    function retry() {
        if (!failed.size) return;
        failed.clear();
        statusMessage("Loading streets…");
        tiles.redraw();
    }
    tiles.on("tileerror", ({tile}) => {
        failed.add(tile);
        if (failed.size === 1) statusMessage("Street tiles unavailable", retry);
    });
    tiles.on("tileunload", ({tile}) => {
        if (failed.delete(tile) && !failed.size) statusMessage("");
    });
    tiles.on("load", () => {
        if (!failed.size) statusMessage("");
    });
    window.addEventListener("online", retry);
    statusMessage("Loading streets…");
    tiles.addTo(map);
}

function buildMap(surface) {
    const map = L.map(surface, {
        zoomControl: false, zoomSnap: 0.25, scrollWheelZoom: !mobile.matches, fadeAnimation: false,
    });
    L.control.zoom({position: "topright"}).addTo(map);

    const line = L.geoJSON(trip.geometry, {
        style: {color: "white", weight: 9, opacity: 0.95}, interactive: false,
        attribution: 'Routing © <a href="https://openrouteservice.org/">openrouteservice.org</a> by HeiGIT',
    }).addTo(map);
    L.geoJSON(trip.geometry, {
        style: {color: "#2059d6", weight: 5, opacity: 1}, interactive: false,
    }).addTo(map);
    const bounds = line.getBounds();
    trip.fuel_stops.forEach(stop => bounds.extend([stop.latitude, stop.longitude]));
    function fitRoute() {
        map.closePopup();
        map.fitBounds(bounds, {
            paddingTopLeft: [80, 90], paddingBottomRight: [80, 80], maxZoom: 15, animate: false,
        });
    }
    // Leaflet creates marker DOM elements only after the first view is set.
    fitRoute();

    function marker(coordinates, label, kind, number = "") {
        const size = number ? 32 : 20;
        const icon = L.divIcon({className: "pin " + kind, html: String(number), iconSize: [size, size]});
        const pin = L.marker(coordinates, {icon, title: label}).addTo(map);
        pin.getElement().setAttribute("aria-label", label);
        return pin;
    }

    function endpoint(pair, name, kind) {
        const above = pair[1] >= bounds.getCenter().lat;
        marker([pair[1], pair[0]], name, kind).bindTooltip(textElement("span", name), {
            permanent: true, direction: above ? "top" : "bottom", offset: [0, above ? -9 : 9],
            opacity: 1,
        });
    }
    endpoint(points[0], trip.start, "start");
    endpoint(points[points.length - 1], trip.finish, "finish");

    const pins = trip.fuel_stops.map((stop, index) => {
        const coordinates = [stop.latitude, stop.longitude];
        const pin = marker(coordinates, "Stop " + (index + 1) + ", " + stop.city, "fuel", index + 1);
        pin.bindPopup(popup(stop), {offset: [0, -11], maxWidth: 236});
        pin.on("popupopen", () => {
            selectStop(index);
            if (!mobile.matches) cards[index].scrollIntoView({block: "nearest"});
        });
        pin.on("popupclose", () => {
            if (cards[index].open) selectStop(-1);
        });
        return pin;
    });

    markers = pins.map(pin => pin.getElement());
    overview = fitRoute;
    showStop = (index) => {
        map.closePopup();
        map.setView(pins[index].getLatLng(), 13, {animate: false});
        pins[index].openPopup();
    };
    fitButton.hidden = false;
    new ResizeObserver(() => map.invalidateSize()).observe(surface);
    return map;
}

// Render the embedded plan without waiting for the interactive map library.
function buildSketch() {
    mapElement.classList.add("sketch");
    statusMessage("Loading interactive map… · " + trip.attribution);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("width", "100%");
    svg.setAttribute("height", "100%");
    const line = document.createElementNS(svg.namespaceURI, "polyline");
    line.setAttribute("stroke", "#2059d6");
    line.setAttribute("stroke-width", "5");
    line.setAttribute("stroke-linejoin", "round");
    line.setAttribute("fill", "none");
    svg.appendChild(line);
    mapElement.appendChild(svg);

    const project = ([lon, lat]) => [lon, -Math.asinh(Math.tan(lat * Math.PI / 180)) * 180 / Math.PI];
    const projected = points.map(project);
    const pins = trip.fuel_stops.map((stop, i) => {
        const pin = textElement("button", i + 1, "pin");
        pin.setAttribute("aria-label", "Stop " + (i + 1) + ", " + stop.city);
        pin.addEventListener("click", () => {
            selectStop(i);
            cards[i].scrollIntoView({block: "nearest"});
        });
        markers.push(pin);
        mapElement.appendChild(pin);
        return [pin, project([stop.longitude, stop.latitude])];
    });
    const labels = [trip.start, trip.finish].map((name, i) => {
        const label = textElement("span", name, "endpoint");
        mapElement.appendChild(label);
        return [label, i ? projected[projected.length - 1] : projected[0]];
    });

    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const [x, y] of [...projected, ...pins.map(p => p[1])]) {
        minX = Math.min(minX, x);
        maxX = Math.max(maxX, x);
        minY = Math.min(minY, y);
        maxY = Math.max(maxY, y);
    }
    function draw() {
        const w = mapElement.clientWidth, h = mapElement.clientHeight;
        const scale = Math.min((w - 152) / (maxX - minX), (h - 136) / (maxY - minY));
        const toPixel = ([px, py]) => [
            w / 2 + (px - (minX + maxX) / 2) * scale,
            h / 2 - 20 + (py - (minY + maxY) / 2) * scale,
        ];
        line.setAttribute("points", projected.map(toPixel).join(" "));
        for (const [pin, coord] of [...pins, ...labels]) {
            const [left, top] = toPixel(coord);
            pin.style.left = left + "px";
            pin.style.top = top + "px";
        }
    }
    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(mapElement);
    return () => observer.disconnect();
}

function loadAsset(element) {
    return new Promise((resolve, reject) => {
        element.onload = resolve;
        element.onerror = reject;
        // Keep the app's own CSS after Leaflet's defaults.
        document.head.insertBefore(element, document.querySelector('link[rel="stylesheet"]'));
    });
}

async function initializeMap() {
    const stopDrawing = buildSketch();
    const style = document.createElement("link");
    style.rel = "stylesheet";
    style.href = mapElement.dataset.leafletCss;
    const script = document.createElement("script");
    script.src = mapElement.dataset.leafletJs;
    // Keep the preview in place until Leaflet has drawn the route.
    const surface = document.createElement("div");
    surface.className = "interactive-map";
    let map;
    try {
        await Promise.all([loadAsset(style), loadAsset(script)]);
        mapElement.appendChild(surface);
        map = buildMap(surface);
    } catch {
        surface.remove();
        statusMessage("Route overview · " + trip.attribution);
        return;
    }
    stopDrawing();
    mapElement.classList.remove("sketch");
    mapElement.replaceChildren(surface);
    const selected = cards.findIndex(card => card.open);
    if (selected >= 0) showStop(selected);
    addStreetTiles(map);
}

// Measure the canvas after the page styles load. Leaflet and tiles load separately.
window.addEventListener("load", initializeMap, {once: true});

cards.forEach((card, i) => {
    card.querySelector("summary").addEventListener("click", event => {
        event.preventDefault();
        if (card.open) {
            selectStop(-1);
            overview();
        } else {
            showStop(i);
            selectStop(i);
            if (mobile.matches) mapElement.scrollIntoView({behavior: animate ? "smooth" : "instant"});
        }
    });
});
fitButton.addEventListener("click", () => {
    selectStop(-1);
    overview();
});
document.getElementById("print").addEventListener("click", () => window.print());
