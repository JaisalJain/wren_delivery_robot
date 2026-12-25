# Design notes

Two pages, one family. Guests order from the iPad beside the bed and watch Wren come. Staff see what to load.

## The idea
A grand hotel already has a printed language: the breakfast card you fill in and hang on the door, the plan of the
floor on the back of the room door, the brass number, the runner in the corridor. The pages use those four things and
nothing else.

| Printed thing | Where it appears |
| --- | --- |
| Breakfast card | The order page. Every line starts with a small empty square. Touch the line and a number is written in it. |
| Floor plan | The live view. The hotel is an L, and the sentence is set in the empty corner of the L, like the title on an architect's sheet. |
| Brass door number | Room numbers, large, in the carved figures of the display face. |
| Corridor runner | Bottle green with a thin ochre line along its edge. The one main button is a small piece of it. When Wren arrives, the whole screen becomes it. |

**The one bold thing** is the arrival. The screen goes from paper to runner, and the ochre line round its edge is the
two minutes: it shortens as time passes. Everything else stays quiet so that this is impossible to miss.

## Type
| Face | Role | Why |
| --- | --- | --- |
| Della Respira | Names, room numbers, the key sentence, item names, the countdown | Drawn after an American lettering face of 1902, itself taken from carved Florentine inscriptions. Low contrast, so it holds at a distance and at low brightness. Its narrow figures look like a number on a door. |
| Ysabeau Medium, Semibold | Everything else | A sans built on Garamond's proportions. It shares the serif's skeleton, so the two sit together without competing. Set with lining figures. |

Both are bundled in `src/fonts` with their licences. There is one weight of the serif; size does the work, never bold.
No capitals-only labels, no letter-spaced headings, no word picked out in italics.

| Use | Landscape 1180 | Landscape 1024 | Portrait | Staff laptop |
| --- | --- | --- | --- | --- |
| Arrival sentence | 150 | 130 | 136 | |
| Countdown | 92 | 80 | 92 | |
| Room to load | 140 | 140 | 170 | 200 |
| Key sentence | 58 | 50 | 60 | 38 |
| Time left | 34 | 30 | 36 | 24 |
| Item name | 29 | 27 | 30 | 34 |
| Text | 21 | 20 | 22 | 19 |
| Smallest | 19 | 18 | 19 | 17 |

Sizes in CSS pixels. The staff page uses its own, smaller text at every size, because it is read standing at the counter.

## Colour
| Name | Value | Use |
| --- | --- | --- |
| Paper | `#E9E1D3` | Every page |
| Slip | `#F3EDE1` | The floor on the plan, the squares on the card, the staff's loading slip |
| Travertine | `#CFC2AC` | Walls on the plan |
| Walnut | `#4A2F20` | Text, lines. 9.4:1 on paper |
| Pale walnut | `#6B4E3C` | Second-level text. 5.8:1 on paper |
| Bottle green | `#1F3A30` | The main action, Wren, the arrival. 9.5:1 against paper |
| Ochre | `#B98A3E` | Lines on green only. Never text |
| Brass | `#86642A` | Wren's route on the plan. 4.7:1 on the floor |
| Rust | `#8A3F25` | Something needs a person. 5.7:1 on paper |

Rust is slightly deeper than the velvet in the lobby, so that small text on it stays easy to read.

## Screens
Lengths are for 1180 × 820. Margins are 44 px, 36 px at 1024.

### Order card
```
 The Solenne                                              Room 105
                         [ ]  Still water        500 ml glass bottle
 What may we             [2]  Sparkling water    500 ml glass bottle   −
 bring you?              [ ]  Bath towel         Egyptian cotton
                         [1]  Hand towel         Egyptian cotton       −
 Everything on this      [ ]  Dental kit         Brush and paste
 card is compli...       [ ]  Shaving kit        Razor and balm
                         [ ]  Shampoo and soap   Set of three
 4 items for room 105    [ ]  Slippers           One pair
 [ Send order      ]     [ ]  Tea selection      Six sachets
```
- The whole line is the target, 67 px high or more. One touch adds one. The minus appears only where there is something to take away.
- Two bottles of water: touch, touch, **Send order**. Three taps.
- There is no button until there is something to send. Its place says what to do instead. The first touch brings it.
- After a refusal the sentence stands above the button in rust, and the card stays as the guest filled it in.
- At six items the empty lines go pale and the page says that six is a full load for Wren.
- Portrait: the question sits above the list and the button below it.

### Live view
```
 The Solenne                                              Room 105
                                                      ┌──────┐
 Wren is on its way                                  ┌┘      │
 to you.                                             └┐      │
 About 2 minutes                                      │      │
                                                      │      │
 ┌─────────┐                         ┌105┐            │      │
 │         └─────────────────────────┘   └────────────┘      │
 │ lobby       ·  ·  ·  ·  ·  ▶                              │
 │         ┌─────────────────────────────────────────────────┘
 └─────────┘   2 still water, 1 bath towel          Cancel order
```
- Text is left-aligned and hung from the top of the empty corner. What was ordered sits under the corridor.
- In portrait the plan turns: the lobby is at the bottom, the corridor runs up the right-hand side, and the sentence has
  the tall space on the left. The plan stays large and the type stays large.
- The same composition carries every state from ordering to how it ended, so the eye never has to search again. Only the
  sentence, the time and Wren change.
- Nothing asks for attention once the order has ended, with one exception: when nobody came to the door, the green button offers
  to order the same again, and the card opens with it already filled in.

### Arrival
Green to the edges, the ochre line inset, one sentence, what is on the shelf, the time, and **Got it**. Left-aligned.
When the line is down the countdown goes on by itself. Once it is over the page no longer claims that Wren is there: it says that Wren may
have left, and **Got it** is gone.

### Staff
```
 The Solenne                                Battery 82%   Sign out
 ┌ slip ───────────────┐
 │ Load for room       │   Wren is at its dock.      ┌──────┐
 │ 105                 │                             │      │
 │                     │  ┌──────┐   ┌─┐  ┌─┐ ┌─┐    │      │
 │ 2  Still water      │  │      └────────────────────┘      │
 │ 1  Bath towel       │  └──────┘
 │                     │  Waiting               Came back
 │ [Loaded, send Wren] │  102  3 items  4 min   107  1 item  Clear
 └─────────────────────┘
```
- The slip on the left is always the next thing for a person to do. It answers "what do I load now". When Wren needs
  help, the slip turns rust and the main button becomes **Try docking again**.
- With nothing to do there is no slip at all, only a line on the paper. A slip on the counter means work.
- While Wren is out, the slip shows the next order, so that it can be made ready.
- There is never more than one filled button. Everything else is underlined text. Cancelling asks once more, in the same place.
- Where Wren is, is told in the delivery service's own words, because it also knows about blocked ways and unreadable tags.
- Room numbers are the key to everything, so they are the biggest thing in every list.
- In portrait the slip lies across the top, with the items beside the number.

### Staff passcode
Six of the card's squares, and a pad of brass-plate numbers to fill them. The sixth digit opens the desk, so there is no button to press.

## The plan
Drawn from `/api/map`, nothing typed in by hand.
- The wall is the outline, stroked in travertine with a fine walnut line on each side.
- Furniture inside the outline gets the finest line. Furniture inside guest rooms is left out: it is nobody's business.
- On a guest's page only their own door is named and filled in green. Staff see every number.
- Wren is drawn from above: rounded front, round turret, larger than life so that it can be seen from a bed.
- The brass line ahead of Wren is the way still to go. It is worked out once for each door, through the middle of the free floor,
  and gets shorter as Wren moves.
- Positions arrive five times a second. The mark is drawn a quarter of a second behind and moves evenly between them.
- When the connection drops, Wren becomes an outline: this is where it was, not where it is. Buttons that cannot work disappear
  until the connection is back, and keep their place so that nothing jumps.
- An attempt to connect gets five seconds, then the page makes a new one.

## Quick taps
What a tap changes often stands in the same place as what comes next. So a button that has just appeared does nothing for 0.7 seconds
(`Resting` in `src/ui.tsx`, `useRest` in `src/hooks.ts`). It looks as always, because anything that lights up later would flash. This holds for the
staff's slip and lists, the question before a cancellation, the order card, the live view and **Got it**. For screen readers and for tests such
a button is `aria-disabled` during that time.

## How long an order stays on the iPad
A delivered order stays for three minutes, a cancelled one for one. One that came back stays until staff have cleared it, and ten minutes more, or until the
guest puts it away. The gateway keeps to the ten minutes for every order; with the line down the page counts them itself.

## Motion
Four things move, and only for a reason.
1. The count is inked into its square, 0.18 s.
2. After **Send order** the plan is drawn, line by line, once, 1.6 s.
3. Wren moves along the plan.
4. On arrival the green opens out from the guest's own door on the plan and fills the screen, 0.9 s, with a soft two-note bell.

With reduced motion the first, second and fourth are immediate, and Wren steps along every two seconds.

## Sound
Two struck-bell notes made in the browser, no audio file. Browsers stay silent until the page has been touched. Ordering is a
touch, so the bell is normally ready. After a reload it may not be, and then the page offers **Ring a bell when Wren arrives**, and rings it
once so the guest knows what to listen for.
It rings on arrival and once more, softer, with thirty seconds left.

## Words
Plain, short, never sorry and never vague. Each state says what is happening and what happens next. No error codes, no
exclamation marks. A button keeps its name everywhere.

## What a template would have done
| The usual answer | Here |
| --- | --- |
| A plus and minus on every row | The square is the control. The minus exists only when it is useful |
| A basket panel repeating what was chosen | The card already shows it, in the squares |
| A progress bar with four labelled steps | The plan. How far away Wren is can be seen |
| A map in a card with rounded corners | The plan is the page, and the type is set inside the drawing |
| A pop-up saying the delivery has arrived | The whole screen changes material |
| A round countdown | The edge of the runner |
| A staff table with coloured status labels | One slip with the next job, and two short lists |
| A spinner when the connection drops | Wren turns to an outline and the sentence says so |

## Checking it
`npm test` uses both pages in a real browser against the mock gateway: whole deliveries, dropped connections, refusals, keyboard,
reduced motion. `npm run screens` takes a picture of every state at every size and checks touch targets, contrast, overlapping
text, and that nothing is loaded from outside. `tests/gateway.ts` does whole deliveries against the real gateway.
