# order-to-label

A shipping desk for small Shopify shops in Spain. It catches bad addresses, makes the Correos label with your own contract, and adds the tracking code to Shopify.

![Fixing a wrong postcode and making a label in the demo](docs/demo.gif)

**Try it now.** You need Python 3.10 or newer. There is nothing to install and no keys to add.

```
python3 order_to_label.py --demo
```

The demo has seven made-up orders. One postcode is wrong, one street has no number, one needs customs papers, and one shipment gets no answer from Correos.

> Status: the demo and the tests work. Reading real orders from Shopify works, also on the Basic plan. Making a real Correos label and adding tracking are written but not yet tested by this tool on a real order.

Unofficial project, not affiliated with Correos or Shopify.

## What it does

- **Checks every address before you pay.** The first two digits of a Spanish postcode are the province. If they do not match the order, you see it.
- **Splits the address for you.** Correos wants street, number and floor apart. You review the result and can change any field.
- **Fills in the weight.** If Shopify has no weight, it uses your usual weight per item and marks it as estimated.
- **Makes one label or all the ready ones.** You always see what will be sent before you confirm.
- **Adds tracking to Shopify.** Shopify can email the customer.
- **Speaks Spanish and English.**

## Use it with your shop

You need a Correos contract with API access, a Shopify shop on any plan, and [Node.js](https://nodejs.org) for Shopify's official tool.

1. Double-click **Open order-to-label.command** on a Mac, or run `python3 order_to_label.py`.
2. Type your website and approve access in Shopify. It finds your shop and copies your sender address. There is no Shopify app to create.
3. Paste your Correos keys and contract numbers.

That is all, and you only do it once. After that, your paid orders are there each time you open it, with the address and weight filled in. Press **Create the ready labels** and confirm.

To change something later, run `python3 order_to_label.py setup`.

## Why it is safe

- **It never makes a second label by itself.** A record is written before Correos is asked. If the answer is lost, the order is blocked until you look in your Correos account.
- **It continues where it stopped.** If the shipment exists but the label or the tracking failed, only the missing step runs again.
- **It checks the order again before paying.** If somebody shipped, changed or cancelled it, the tool stops.
- **Your keys stay on your computer.** They are in `~/.order-to-label/.env`, outside this folder, and on Mac and Linux only your user can read them. There is no server in the middle.
- **Other websites cannot use it.** The page answers only on your computer, with a new key each time it opens.
- **It cannot change products, prices or customers.** You approve two permissions: read orders, and add shipments to them.

## Limits

- Mainland Spain and the Balearic Islands only. The rest of the EU comes next. The Canary Islands, Ceuta, Melilla and countries outside the EU need customs papers, so those orders are stopped.
- One parcel per order, up to 30 kg.
- Use it on one computer. Two computers do not share their records.
- It does not check that the street exists.
- Shopify decides how long its login lasts. If it expires, a button opens the login again.
- Labels contain customer data and stay in `~/.order-to-label/shipments` until you delete them.

## How the code is organised

| File | Job |
|---|---|
| `address.py` | Splits and checks addresses |
| `shopify.py`, `correos.py` | Talk to each service |
| `shipping.py` | Ships one order, step by step, and never twice |
| `desk.py`, `desk.html` | The local page |
| `setup.py`, `setup.html` | The first-time setup page |
| `demo.py` | Made-up orders and a fake Correos |

Run the tests with `python3 -m unittest`. They use no network.

Built with help from AI (Claude, Codex and Gemini). MIT license.
