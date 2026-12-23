/**
 * What the page Zubehör (site/app/accessories.mjs) lists: cables, power, cards and the rest around the Electribe 2.
 * The facts behind each entry come from Korg's owner's manual (sockets on page 7, power and cards on page 8,
 * specifications on page 19) and its specification page; what neither proves has no entry (docs/ideen/114-zubehoer-tab.md).
 *
 * `text` says what it is good for, `care` what to look out for. `link` is the place for an offer: an https address there
 * shows a button in the card and the ad notice at the top of the page. As long as every `link` is null, neither shows.
 */
export const ACCESSORIES = [
  { group: "accessories.group.computer", id: "usb", icon: "usb", link: null,
    title: "accessories.usb.title", text: "accessories.usb.text", care: "accessories.usb.care" },
  { group: "accessories.group.computer", id: "usb-c", icon: "usb", link: null,
    title: "accessories.usbC.title", text: "accessories.usbC.text", care: "accessories.usbC.care" },
  { group: "accessories.group.computer", id: "phone-jack", icon: "phone", link: null,
    title: "accessories.phoneJack.title", text: "accessories.phoneJack.text", care: "accessories.phoneJack.care" },

  { group: "accessories.group.audio", id: "out", icon: "jack", link: null,
    title: "accessories.out.title", text: "accessories.out.text", care: "accessories.out.care" },
  { group: "accessories.group.audio", id: "rca", icon: "speaker", link: null,
    title: "accessories.rca.title", text: "accessories.rca.text", care: "accessories.rca.care" },
  { group: "accessories.group.audio", id: "in", icon: "jack", link: null,
    title: "accessories.in.title", text: "accessories.in.text", care: "accessories.in.care" },

  { group: "accessories.group.sync", id: "sync", icon: "clock", link: null,
    title: "accessories.sync.title", text: "accessories.sync.text", care: "accessories.sync.care" },
  { group: "accessories.group.sync", id: "midi-adapter", icon: "midi", link: null,
    title: "accessories.midiAdapter.title", text: "accessories.midiAdapter.text", care: "accessories.midiAdapter.care" },
  { group: "accessories.group.sync", id: "midi-cable", icon: "midi", link: null,
    title: "accessories.midiCable.title", text: "accessories.midiCable.text", care: "accessories.midiCable.care" },

  { group: "accessories.group.power", id: "mains", icon: "plug", link: null,
    title: "accessories.mains.title", text: "accessories.mains.text", care: "accessories.mains.care" },
  { group: "accessories.group.power", id: "battery", icon: "battery", link: null,
    title: "accessories.battery.title", text: "accessories.battery.text", care: "accessories.battery.care" },

  { group: "accessories.group.storage", id: "card", icon: "sdCard", link: null,
    title: "accessories.card.title", text: "accessories.card.text", care: "accessories.card.care" },
  { group: "accessories.group.storage", id: "reader", icon: "cardReader", link: null,
    title: "accessories.reader.title", text: "accessories.reader.text", care: "accessories.reader.care" },

  { group: "accessories.group.other", id: "headphones", icon: "headphones", link: null,
    title: "accessories.headphones.title", text: "accessories.headphones.text", care: "accessories.headphones.care" },
  { group: "accessories.group.other", id: "bag", icon: "bag", link: null,
    title: "accessories.bag.title", text: "accessories.bag.text", care: "accessories.bag.care" },
];
