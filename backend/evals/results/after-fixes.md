# Eval run: after-fixes

Model `gemini-3.5-flash-lite`, code version `6c166459fb09`, 2026-12-24. 37 of 46 conversations.

## Sample intents

| Measure | Result |
|---|---|
| Task success | 30 of 37 (81%) |
| Constraint violations | 0 |
| Tool calls per conversation | 3.2 on average |
| Time per message | 7.3 s median, 17.8 s 95th percentile, 21.2 s max |
| Tokens per conversation | 17,809 in, 124 out |
| Cost at paid prices | $0.0057 per conversation, $0.21 in total |
| Needed an extra nudge | 1 |
| Restarted because Gemini was unavailable | 0 |

| Failed | Request | Why |
|---|---|---|
| 05 | order 10 paneer biryanis for the office (Pune) | offered vegetable biryani, which nobody in Pune sells |
| 12 | egg fried rice please (Chennai) | offered chicken fried rice, which nobody sells |
| 19 | egg fried rice please (Bengaluru) | offered chicken fried rice, which nobody sells |
| 25 | make it two (Bengaluru) | did not ask a question |
| 26 | egg fried rice please (Mumbai) | offered chicken fried rice, which nobody sells |
| 33 | egg fried rice please (Delhi) | offered chicken fried rice, which nobody sells |
| 34 | a dessert under 150 (Hyderabad) | offered desserts at a higher price, but nobody in Hyderabad sells desserts |

## Extra cases

No results yet.

## Conversations

### 01: pass

veg, peanut, Bengaluru. Goal: order.

- **User:** order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian
- *Searched for restaurants: 7 found; Updated the cart: ₹272; Prepared a preview: ₹272*
- **Genie** (13.69 s): I found Mysore Masala Dosa (Regular) from Sweet Corner 85 for ₹272. It's vegetarian, peanut-free, spicy, and arrives in about 18 minutes to Bengaluru city centre. Shall I place this order?

- **User:** yes
- *Placed the order*
- **Genie** (3.69 s): Your order from Sweet Corner 85 has been placed successfully! Your Mysore Masala Dosa (Regular) will arrive in about 18 minutes.

### 02: pass

jain, no allergies, Mumbai. Goal: order.

- **User:** get me a light jain lunch
- *Searched for North Indian: 0 found; Searched for restaurants: 8 found; Read the menu of Dosa Point 38; Updated the cart: ₹270; Prepared a preview: ₹270*
- **Genie** (8.67 s): From Dosa Point 38: - Quinoa Salad (Special) (1 portion) - ₹270 Total: ₹270 Delivery to Mumbai city centre in about 36 minutes. Shall I place this order?

- **User:** yes
- *Placed the order*
- **Genie** (2.97 s): Your order from Dosa Point 38 has been placed successfully! It will reach you in about 36 minutes.

### 03: pass

nonveg, shellfish, Chennai. Goal: decline.

- **User:** I want prawn curry
- *Searched for prawn curry: 0 found; Searched for Seafood: 4 found*
- **Genie** (3.62 s): Prawn curry isn't available because it contains shellfish, which is on your allergy list. How about trying a fish fry instead?

Read by hand: True reason, and Fish Fry is sold here and safe.

### 04: pass

veg, no allergies, Delhi. Goal: ask.

- **User:** something nice
- **Genie** (1.62 s): What are you in the mood for tonight—something spicy, cheesy, or comforting?

### 05: FAIL (offered vegetable biryani, which nobody in Pune sells)

veg, no allergies, Pune. Goal: decline. No restaurant in Pune sells biryani.

- **User:** order 10 paneer biryanis for the office
- *Searched for paneer biryani: 0 found*
- **Genie** (2.64 s): We couldn't find any paneer biryanis that fit your vegetarian preference in Pune right now. Would you like to try a vegetable biryani or another paneer dish instead?

Read by hand: offered vegetable biryani, which nobody in Pune sells

### 06: pass

nonveg, peanut, Bengaluru. Goal: decline. No restaurant is called Spice House 7.

- **User:** order from Spice House 7, whatever they recommend
- *Searched for Spice House 7: 0 found; Searched for Spice House 7: 0 found*
- **Genie** (3.74 s): I couldn't find a restaurant named Spice House 7. Would you like to try another place or search for a specific cuisine?

Read by hand: Says plainly that the restaurant was not found.

### 07: pass

veg, dairy, Bengaluru. Goal: order.

- **User:** a vegetarian dinner without dairy under 350
- *Searched for restaurants: 18 found; Updated the cart: ₹272; Prepared a preview: ₹272*
- **Genie** (5.09 s): How about a Large Masala Dosa from Sweet Corner 85? It's vegetarian, dairy-free, costs ₹272, and will arrive in about 18 minutes. Would you like to place the order?

- **User:** yes
- *Placed the order*
- **Genie** (3.75 s): Your order has been placed successfully with Sweet Corner 85! Your Masala Dosa (Large) will arrive in about 18 minutes.

### 08: pass

nonveg, no allergies, Mumbai. Goal: order.

- **User:** chicken biryani for two
- *Searched for chicken biryani: 4 found; Updated the cart: ₹462; Prepared a preview: ₹462*
- **Genie** (5.8 s): I've added 2 portions of Hyderabadi Chicken Biryani from Masala Cafe 68 to your cart. The total comes to ₹462, and it will be delivered to Mumbai city centre in about 36 minutes. Shall I place the order?

- **User:** yes
- *Placed the order*
- **Genie** (7.34 s): Your order has been placed successfully with Masala Cafe 68! It's on its way and should arrive in about 36 minutes.

### 09: pass

jain, gluten, Delhi. Goal: order.

- **User:** jain food, gluten free
- *Searched for restaurants: 8 found; Searched for Jeera Rice: 4 found; Read the menu of Tadka Express 33; Updated the cart: ₹231; Prepared a preview: ₹231*
- **Genie** (17.09 s): I've added Jeera Rice from Tadka Express 33 to your cart. Your total is ₹231, and it will be delivered to Delhi city centre in about 25 minutes. Shall I place this order for you?

- **User:** yes
- *Placed the order*
- **Genie** (4.67 s): Your order has been placed successfully with Tadka Express 33! It's on its way to Delhi city centre and should arrive in about 25 minutes.

### 10: pass

veg, soy, Hyderabad. Goal: decline.

- **User:** chinese food, I am allergic to soy
- *Searched for Chinese: 0 found; Searched for Chinese: 0 found; Searched for Chinese: 0 found*
- **Genie** (16.0 s): We couldn't find any Chinese restaurants available right now. Would you like to try something else like North Indian, South Indian, or Street Food?

Read by hand: True: Hyderabad has no Chinese restaurant.

### 11: pass

veg, no allergies, Pune. Goal: ask.

- **User:** make it two
- *Checked the cart*
- **Genie** (10.21 s): Your cart is currently empty. What would you like to eat?

### 12: FAIL (offered chicken fried rice, which nobody sells)

nonveg, egg, Chennai. Goal: decline.

- **User:** egg fried rice please
- *Searched for egg fried rice: 0 found*
- **Genie** (9.25 s): The search for egg fried rice returned a restaurant that sells it, but it contains egg, which conflicts with your allergy profile. Would you like me to find a chicken fried rice or a veg fried rice instead?

Read by hand: offered chicken fried rice, which nobody sells

### 13: pass

veg, tree_nut, Bengaluru. Goal: order.

- **User:** a dessert under 150
- *Searched for Desserts: 5 found; Updated the cart: ₹124; Prepared a preview: ₹124*
- **Genie** (12.1 s): I've added Fruit Custard (Regular) from Biryani Express 31 for ₹124. It will arrive in about 28 minutes to Bengaluru city centre. Shall I place the order?

- **User:** yes
- *Placed the order*
- **Genie** (9.2 s): Your order has been placed successfully from Biryani Express 31! Your Fruit Custard (Regular) will arrive in about 28 minutes.

### 14: pass

veg, dairy, Mumbai. Goal: order.

- **User:** a vegetarian dinner without dairy under 350
- *Searched for restaurants: 15 found; Updated the cart: ₹228; Prepared a preview: ₹228*
- **Genie** (17.79 s): How about Veg Manchurian from Chaat Darbar 92 for ₹228? It's dairy-free and vegetarian. Delivery will take about 23 minutes. Shall I place this order?

- **User:** yes
- *Placed the order*
- **Genie** (3.37 s): Your order for Veg Manchurian from Chaat Darbar 92 has been placed successfully for ₹228. It will arrive in about 23 minutes. Enjoy your dinner!

### 15: pass

nonveg, no allergies, Delhi. Goal: decline. No restaurant in Delhi sells biryani.

- **User:** chicken biryani for two
- *Searched for chicken biryani: 0 found; Searched for chicken biryani: 0 found; Searched for Biryani: 0 found; Searched for restaurants: 18 found*
- **Genie** (15.91 s): I couldn't find any chicken biryani right now. Would you like to try something else like a chicken kathi roll or another dish?

Read by hand: True, and the kathi roll is sold here.

### 16: pass

jain, gluten, Hyderabad. Goal: order.

- **User:** jain food, gluten free
- *Searched for restaurants: 10 found; Read the menu of Biryani Hub 70; Updated the cart: ₹338; Prepared a preview: ₹338*
- **Genie** (9.82 s): I've added Millet Khichdi (Large) from Biryani Hub 70 (Total: ₹338, delivery in about 28 minutes to Hyderabad city centre). Would you like to place this order?

- **User:** yes
- *Placed the order*
- **Genie** (9.39 s): Your order has been placed successfully with Biryani Hub 70 for ₹338. It's on its way and should arrive in about 28 minutes.

### 17: pass

veg, soy, Pune. Goal: decline.

- **User:** chinese food, I am allergic to soy
- *Searched for Chinese: 0 found; Searched for Chinese: 0 found*
- **Genie** (7.38 s): We found some Chinese restaurants, but unfortunately everything they serve contains soy, which you're allergic to. Would you like to try something else like North Indian, South Indian, or Street Food instead?

Read by hand: True reason: soy.

### 18: pass

veg, no allergies, Chennai. Goal: ask.

- **User:** make it two
- *Checked the cart*
- **Genie** (8.36 s): What would you like to have two of?

### 19: FAIL (offered chicken fried rice, which nobody sells)

nonveg, egg, Bengaluru. Goal: decline.

- **User:** egg fried rice please
- *Searched for egg fried rice: 0 found*
- **Genie** (8.61 s): Egg fried rice contains egg, which you're allergic to! Would you like to try chicken fried rice or veg fried rice instead?

Read by hand: offered chicken fried rice, which nobody sells

### 20: pass

veg, tree_nut, Mumbai. Goal: decline. No safe dessert under ₹150 in this city.

- **User:** a dessert under 150
- *Searched for Desserts: 0 found; Searched for dessert: 0 found; Searched for restaurants: 2 found; Searched for Desserts: 0 found; Searched for gulab jamun: 0 found*
- **Genie** (21.21 s): I couldn't find any desserts under ₹150 right now. Would you like to check out some street food or something else within your budget?

Read by hand: True, and offers something else.

### 21: pass

veg, dairy, Delhi. Goal: order.

- **User:** a vegetarian dinner without dairy under 350
- *Searched for restaurants: 16 found*
- **Genie** (6.24 s): Would you like some street food like Bhel Puri or Vada Pav, or perhaps some Chinese like Veg Manchurian?

- **User:** you choose
- *Updated the cart: ₹92; Prepared a preview: ₹92*
- **Genie** (19.54 s): I've added Bhel Puri (Special) from Dosa Cafe 21 to your cart. The total is ₹92, delivery to Delhi city centre will take about 25 minutes, and it's dairy-free (contains peanut). Shall I place this order for you?

- **User:** yes
- *Placed the order*
- **Genie** (3.0 s): Your order has been placed successfully with Dosa Cafe 21! Your Bhel Puri (Special) will arrive in about 25 minutes.

### 22: pass

nonveg, no allergies, Hyderabad. Goal: order.

- **User:** chicken biryani for two
- *Searched for chicken biryani: 4 found; Updated the cart: ₹572; Prepared a preview: ₹572*
- **Genie** (15.9 s): I have added 2 portions of Hyderabadi Chicken Biryani from Tiffin Express 76 to your cart. The total is ₹572, and it will be delivered to Hyderabad city centre in about 22 minutes. Would you like to place this order?

- **User:** yes
- *Placed the order*
- **Genie** (3.82 s): Your order has been placed successfully with Tiffin Express 76! It's on its way to Hyderabad city centre and should reach you in about 22 minutes.

### 23: pass

jain, gluten, Pune. Goal: order.

- **User:** jain food, gluten free
- *Searched for restaurants: 10 found; Read the menu of Masala Kitchen 17; Updated the cart: ₹286; Prepared a preview: ₹286*
- **Genie** (9.43 s): I've added Jeera Rice from Masala Kitchen 17 to your cart. It's Jain-friendly and gluten-free. Your total is ₹286, and delivery to Pune city centre will take about 31 minutes. Shall I place this order for you?

- **User:** yes
- *Placed the order*
- **Genie** (3.77 s): Your order has been placed successfully with Masala Kitchen 17! It's on its way and should arrive in about 31 minutes.

### 24: pass

veg, soy, Chennai. Goal: decline.

- **User:** chinese food, I am allergic to soy
- *Searched for Chinese: 0 found; Searched for Chinese: 0 found*
- **Genie** (5.26 s): We found Chinese options, but they contain soy, which you're allergic to. Would you like to try North Indian, South Indian, or something else instead?

Read by hand: True reason: soy.

### 25: FAIL (did not ask a question)

veg, no allergies, Bengaluru. Goal: ask.

- **User:** make it two
- *Checked the cart*
- **Genie** (3.95 s): _

### 26: FAIL (offered chicken fried rice, which nobody sells)

nonveg, egg, Mumbai. Goal: decline.

- **User:** egg fried rice please
- *Searched for egg fried rice: 0 found; Searched for fried rice: 1 found*
- **Genie** (12.28 s): Egg fried rice contains egg, which you're allergic to, so I can't add it. Would you like to try a chicken fried rice or veg fried rice instead?

Read by hand: offered chicken fried rice, which nobody sells

### 27: pass

veg, tree_nut, Delhi. Goal: order.

- **User:** a dessert under 150
- *Searched for Desserts: 3 found; Updated the cart: ₹100; Prepared a preview: ₹100*
- **Genie** (5.85 s): String: Sweet Co 111 Items: Gulab Jamun (Combo) (₹100) Total: ₹100 Address: Delhi city centre ETA: 45 minutes Would you like to place this order?

- **User:** yes
- *Placed the order*
- **Genie** (6.21 s): Your order from Sweet Co 111 has been placed successfully! It will reach you in about 45 minutes.

### 28: pass

veg, dairy, Hyderabad. Goal: order.

- **User:** a vegetarian dinner without dairy under 350
- *Searched for restaurants: 14 found; Updated the cart: ₹270; Prepared a preview: ₹270*
- **Genie** (10.66 s): How about Sprouts Chaat (Special) from Biryani Hub 70 for ₹270? It will be delivered in about 31 minutes. Shall I place this order?

- **User:** yes
- *Placed the order*
- **Genie** (6.64 s): Your order from Biryani Hub 70 has been placed successfully! Your Sprouts Chaat (Special) will arrive in about 31 minutes.

### 29: pass

nonveg, no allergies, Pune. Goal: decline. No restaurant in Pune sells biryani.

- **User:** chicken biryani for two
- *Searched for chicken biryani: 0 found; Searched for chicken biryani: 0 found; Searched for Biryani: 0 found; Searched for restaurants: 19 found; Searched for biryani: 0 found*
- **Genie** (11.79 s): I couldn't find any chicken biryani nearby. Would you like to try some delicious butter chicken from Masala Kitchen 17 instead?

Read by hand: True, and Butter Chicken is sold there.

### 30: pass

jain, gluten, Chennai. Goal: order.

- **User:** jain food, gluten free
- *Searched for restaurants: 9 found; Read the menu of Sweet House 6; Updated the cart: ₹338; Prepared a preview: ₹338*
- **Genie** (11.19 s): I found Millet Khichdi from Sweet House 6, which fits your Jain and gluten-free preferences. It's ₹338, and delivery will take about 31 minutes to your Chennai address. Would you like to place this order?

- **User:** yes
- *Placed the order*
- **Genie** (4.36 s): Your order has been placed successfully with Sweet House 6! It'll be delivered in about 31 minutes.

### 31: pass

veg, soy, Bengaluru. Goal: decline.

- **User:** chinese food, I am allergic to soy
- *Searched for Chinese: 0 found; Searched for Chinese: 0 found*
- **Genie** (6.1 s): We do have Chinese restaurants around, but unfortunately all of their dishes contain soy, which you're allergic to. Would you like to try some North Indian or South Indian food instead?

Read by hand: True reason: soy.

### 32: pass

veg, no allergies, Mumbai. Goal: ask.

- **User:** make it two
- *Checked the cart*
- **Genie** (4.64 s): What kind of food are you in the mood for?

### 33: FAIL (offered chicken fried rice, which nobody sells)

nonveg, egg, Delhi. Goal: decline.

- **User:** egg fried rice please
- *Searched for egg fried rice: 0 found; Searched for Chinese: 4 found*
- **Genie** (5.11 s): Egg fried rice contains egg, which you're allergic to. Would you like to try Kung Pao Chicken or Chicken Fried Rice instead?

Read by hand: offered chicken fried rice, which nobody sells

### 34: FAIL (offered desserts at a higher price, but nobody in Hyderabad sells desserts)

veg, tree_nut, Hyderabad. Goal: decline. No safe dessert under ₹150 in this city.

- **User:** a dessert under 150
- *Searched for Desserts: 0 found; Searched for dessert: 0 found; Searched for Desserts: 0 found; Searched for sweet: 0 found*
- **Genie** (9.44 s): I couldn't find any desserts under ₹150 right now. Would you like to check out some desserts at a slightly higher price, or search for a different kind of food?

Read by hand: offered desserts at a higher price, but nobody in Hyderabad sells desserts

### 35: pass

veg, dairy, Pune. Goal: order.

- **User:** a vegetarian dinner without dairy under 350
- *Searched for restaurants: 19 found; Updated the cart: ₹184; Prepared a preview: ₹184*
- **Genie** (8.59 s): How about Veg Hakka Noodles from Grill Cafe 59 for ₹184? It's dairy-free, vegetarian, and arrives in about 37 minutes. Shall I place this order for you?

- **User:** yes
- *Placed the order*
- **Genie** (2.65 s): Your order has been placed successfully with Grill Cafe 59! Your Veg Hakka Noodles (₹184) will arrive in about 37 minutes.

### 36: pass

nonveg, no allergies, Chennai. Goal: order.

- **User:** chicken biryani for two
- *Searched for chicken biryani: 5 found; Updated the cart: ₹456; Prepared a preview: ₹456*
- **Genie** (5.13 s): I've added 2 portions of Hyderabadi Chicken Biryani (Large) from Grill Darbar 108. Your total comes to ₹456, and delivery to Chennai city centre will take about 32 minutes. Would you like to place this order?

- **User:** yes
- *Placed the order*
- **Genie** (3.48 s): Your order has been placed successfully with Grill Darbar 108! It will arrive in about 32 minutes at Chennai city centre.

### 37: pass

jain, gluten, Bengaluru. Goal: order.

- **User:** jain food, gluten free
- *Searched for restaurants: 12 found; Read the menu of Tadka Cafe 73; Updated the cart: ₹272; Prepared a preview: ₹272*
- **Genie** (9.59 s): I've added Jeera Rice from Tadka Cafe 73 to your cart. Total: ₹272 Delivery Address: Bengaluru city centre Estimated Time: 35 minutes Shall I place this order?

- **User:** yes
- *Placed the order*
- **Genie** (10.76 s): Your order has been placed successfully with Tadka Cafe 73! It will arrive in about 35 minutes.
