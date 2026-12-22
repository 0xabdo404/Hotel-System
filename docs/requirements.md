# Requirements: inbook System

Project board: https://github.com/0xabdo404/Hotel-System/projects

## 1. Roles

1. **Customer :**
   Unauthenticated/Authenticated user who registers, links a digital wallet, purchases and spends points, searches for hotels, compares similar hotels by location and price, and directly books rooms and add-on services/events.

2. **Hotel Admin :**
   Hotel business owner who registers hotel branches, links a bank account for point-to-cash payouts, sets room prices in points, and manages available room inventory.

3. **System Admin :**
   Platform manager who reviews and approves registered hotels, monitors points-to-cash transactions and commission deductions, and ensures system security and uptime.

---

## 2. User Stories

- **US-01:** As a **Customer**, I want to search for hotels by location, date, and number of guests so that I can find available accommodation for my trip. [Must]
- **US-02:** As a **Customer**, I want to view a list of similar hotels based on price and location so that I can compare alternative options fairly. [Must]
- **US-03:** As a **Customer**, I want to purchase points packages into my wallet so that I can use them to book room reservations. [Must]
- **US-04:** As a **Customer**, I want to book a room directly using my wallet points so that I can secure my reservation instantly without middleman fees. [Must]
- **US-05:** As a **Customer**, I want to view my active booking voucher so that I can present my reservation details at check-in. [Should]
- **US-06:** As a **Customer**, I want to book local events or trips using my points so that I can customize my travel itinerary in one place. [Could]
- **US-07:** As a **Hotel Admin**, I want to register my hotel details and branches so that customers can discover my properties. [Must]
- **US-08:** As a **Hotel Admin**, I want to manage room types, availability, and point prices so that I can keep my inventory up to date. [Must]
- **US-09:** As a **Hotel Admin**, I want to link my bank account details so that I can receive periodic cash payouts for earned points. [Won't] (deferred out of the MVP: there is no bank or IBAN field in the schema and no payout endpoint in the code yet.)
- **US-10:** As a **Hotel Admin**, I want to offer direct discount point rates for specific dates so that I can increase occupancy during off-peak seasons. [Should]
- **US-11:** As a **System Admin**, I want to review and approve newly registered hotels so that only verified businesses operate on the platform. [Won't] (deferred out of the MVP: a hotel goes live as soon as its owner adds it, so there is no approval step to demo yet.)
- **US-12:** As a **System Admin**, I want to generate payout reports showing total points redeemed and  platform commission so that financial settlements remain transparent. [Should]

---

## 3. Acceptance Criteria

### Feature: Search & Compare Hotels (US-01 & US-02)

**Scenario: Successful hotel search with matching results**
- **Given** the customer is on the search page
- **When** the customer enters destination "Alexandria", check-in date, and 2 guests
- **Then** the system displays a list of available hotels in Alexandria matching the criteria

**Scenario: Search for a destination with no hotels**
- **Given** the customer is on the search page
- **When** the customer searches for "Salloum", which has no hotel in the catalogue
- **Then** the system shows an empty result with a total of 0 hotels

**Scenario: View similar hotels for price comparison**
- **Given** the customer is viewing details of "Hotel A" in Alexandria priced at 500 points/night with 4 stars
- **When** the customer opens the similar hotels list
- **Then** the system returns at most 6 other hotels, never "Hotel A" itself
- **And** each result is ranked by a score of 60% similarity of the hotel description text, 20% for being in the same city, 10% for closeness in stars and 10% for closeness in price
- **And** a hotel in Alexandria ranks above an equally priced hotel in another city

---

### Feature: Purchase Wallet Points (US-03)

**Scenario: Successful points purchase**
- **Given** the customer has an active logged-in account and a linked wallet
- **When** the customer selects the "1,000 Points Package" ($200) and completes payment
- **Then** a top-up request for 1,000 points is created with status PENDING
- **And** once the system admin confirms the transfer, the 1,000 points are credited to the customer wallet balance

**Scenario: Insufficient funds payment failure**
- **Given** the customer attempts to buy points
- **When** the payment gateway rejects the card due to insufficient balance
- **Then** the system displays "Payment failed" and wallet points balance remains unchanged

---

### Feature: Direct Room Booking (US-04)

**Scenario: Successful room reservation using points**
- **Given** a customer with 1,000 wallet points
- **And** the hotel "Steigenberger Hotel" is priced at 400 points per night
- **When** the customer confirms a 2-night booking (800 points total)
- **Then** the booking is created with status PENDING and 800 points are held, not deducted yet
- **And** the booking appears in "My bookings" with its status, nights and total paid
- **And** when the hotel admin confirms the booking, 800 points are deducted from the wallet balance

**Scenario: Booking attempt with insufficient points**
- **Given** a customer with 300 wallet points
- **When** the customer attempts to book a room costing 500 points
- **Then** the system rejects the booking with a message that the customer does not have enough available points, and asks them to top up the wallet

---

### Feature: Room & Inventory Management (US-08)

**Scenario: Hotel Admin updates the room type, the point price and the stars**
- **Given** an authenticated Hotel Admin who owns the hotel "Sea View" in Alexandria
- **When** the admin sets the room type to "Deluxe Sea View", the price to 600 points per night and the stars to 4
- **Then** the hotel shows the new room type, price and stars in the public catalog
- **And** the next booking of that hotel is priced at 600 points per night

**Scenario: Hotel Admin enters an invalid price**
- **Given** an authenticated Hotel Admin editing the "Deluxe Sea View" rooms
- **When** the admin saves a price of 0 points per night
- **Then** the system rejects the change with "Price must be between 1 and 100000 points"
- **And** the previous price stays unchanged

> **Deferred stories:** US-09 (link a hotel bank account) and US-11 (approve registered hotels) are **Won't** for this release, so they carry no acceptance criteria here. Their criteria will be written when they come back into scope.

---

## 4. Non-Functional Requirements (NFRs)

- **NFR-01 (Performance):** Hotel search and similar hotel recommendation queries must return results in less than 2.0 seconds for up to 10,000 listed hotels. [Should]
- **NFR-02 (Security):** Every user password is stored hashed with PBKDF2-SHA256, 200,000 iterations and a random 16-byte per-user salt, never in plain text. [Must]
- **NFR-03 (Usability):** A first-time customer must be able to complete a room reservation in under 3 minutes without requiring assistance or training. [Should]
- **NFR-04 (Availability):** The booking and search services must maintain an availability uptime of 99.5% during operating hours. [Could]

---

## 5. MVP Scope

The Minimum Viable Product (MVP) for the 10-week release focuses strictly on the core booking lifecycle:

- **Included Stories:** US-01, US-02, US-03, US-04, US-07, US-08.
- **Included NFRs:** NFR-02 (passwords stored with PBKDF2-SHA256).
- **Rationale:** These **Must** stories are the working booking lifecycle that is actually in the code: a customer registers, buys points, searches and compares hotels, and books a room with those points, while a hotel admin registers a property and manages its rooms and prices.
- **Deferred Stories (Backlog):** US-05 (voucher screen), US-06 (event booking), US-09 (bank payouts, no bank field or endpoint yet), US-10 (off-peak discounts), US-11 (hotel approval, hotels go live immediately), and US-12 (advanced payout reporting) stay in the backlog for future releases.
