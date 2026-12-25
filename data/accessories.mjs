/**
 * What the page Zubehör (site/app/accessories.mjs) lists: cables, power, cards and the rest around the Electribe 2.
 * The facts behind each entry come from Korg's owner's manual (sockets on page 7, power and cards on page 8,
 * specifications on page 19) and its specification page; what neither proves has no entry (docs/ideen/114-zubehoer-tab.md).
 *
 * `text` says what it is good for, `care` what to look out for. `product` is one thing in the shop that fits, checked
 * against its product page (list in docs/ideen/114-zubehoer-tab.md), `link` its page; both are null where none is sure.
 * Thomann's /intl/ address leads to the shop of the reader's country. `image` is the address of the product's picture:
 * its file name is the shop's item number. The page loads it from there, no copy is kept. It is null without a product.
 */

/** True once the links carry a partner code: then every button says it is advertising and the page shows the notice. */
export const PARTNER_LINKS = false;

/** Where Thomann serves the pictures of its products. */
export const ACCESSORY_IMAGES = "https://thumbs.static-thomann.de/thumb//bdbmagic/pics/prod/";

export const ACCESSORIES = [
  { group: "accessories.group.computer", id: "usb", icon: "usb", product: "the sssnake USB 2.0 Type A/Micro (2 m)",
    link: "https://www.thomann.de/intl/the_sssnake_usb_2.0_cable_type_a_micro_2m.htm",
    image: `${ACCESSORY_IMAGES}460233.jpg`,
    title: "accessories.usb.title", text: "accessories.usb.text", care: "accessories.usb.care" },
  { group: "accessories.group.computer", id: "usb-c", icon: "usb", product: "the sssnake USB 2.0 Typ C/Micro B (1 m)",
    link: "https://www.thomann.de/intl/the_sssnake_usb_2.0_typ_c_micro_b_cable_1m.htm",
    image: `${ACCESSORY_IMAGES}598172.jpg`,
    title: "accessories.usbC.title", text: "accessories.usbC.text", care: "accessories.usbC.care" },
  { group: "accessories.group.computer", id: "phone-jack", icon: "phone", product: null, link: null, image: null,
    title: "accessories.phoneJack.title", text: "accessories.phoneJack.text", care: "accessories.phoneJack.care" },

  { group: "accessories.group.audio", id: "out", icon: "jack", product: "2 × the sssnake IPP1030 (3 m)",
    link: "https://www.thomann.de/intl/the_sssnake_sk3613_kabel.htm",
    image: `${ACCESSORY_IMAGES}128549.jpg`,
    title: "accessories.out.title", text: "accessories.out.text", care: "accessories.out.care" },
  { group: "accessories.group.audio", id: "rca", icon: "speaker", product: "the sssnake SPR2015 (1.5 m)",
    link: "https://www.thomann.de/intl/the_sssnake_spr2015.htm",
    image: `${ACCESSORY_IMAGES}153219.jpg`,
    title: "accessories.rca.title", text: "accessories.rca.text", care: "accessories.rca.care" },
  { group: "accessories.group.audio", id: "in", icon: "jack", product: "the sssnake 3.5 mm TRS Cable (2.5 m)",
    link: "https://www.thomann.de/intl/the_sssnake_kabel_ministereoklinke.htm",
    image: `${ACCESSORY_IMAGES}160191.jpg`,
    title: "accessories.in.title", text: "accessories.in.text", care: "accessories.in.care" },

  { group: "accessories.group.sync", id: "sync", icon: "clock", product: "the sssnake DD1060 (6 × 60 cm)",
    link: "https://www.thomann.de/intl/the_sssnake_dd1060.htm",
    image: `${ACCESSORY_IMAGES}378881.jpg`,
    title: "accessories.sync.title", text: "accessories.sync.text", care: "accessories.sync.care" },
  { group: "accessories.group.sync", id: "midi-adapter", icon: "midi", product: "Befaco TRS-MIDI Cable A (3 × 1.5 m)",
    link: "https://www.thomann.de/intl/befaco_trs_midi_cable_a.htm",
    image: `${ACCESSORY_IMAGES}498048.jpg`,
    title: "accessories.midiAdapter.title", text: "accessories.midiAdapter.text", care: "accessories.midiAdapter.care" },
  { group: "accessories.group.sync", id: "midi-cable", icon: "midi", product: "the sssnake SK366-2 (2 m)",
    link: "https://www.thomann.de/intl/the_sssnake_sk366-2_red_midi_kabel.htm",
    image: `${ACCESSORY_IMAGES}129093.jpg`,
    title: "accessories.midiCable.title", text: "accessories.midiCable.text", care: "accessories.midiCable.care" },

  { group: "accessories.group.power", id: "mains", icon: "plug", product: "Korg KA-350",
    link: "https://www.thomann.de/intl/korg_ka350_power_supply.htm",
    image: `${ACCESSORY_IMAGES}252302.jpg`,
    title: "accessories.mains.title", text: "accessories.mains.text", care: "accessories.mains.care" },
  { group: "accessories.group.power", id: "battery", icon: "battery", product: "Ansmann maxE AA 2100 mAh (3 × 2)",
    link: "https://www.thomann.de/intl/ansmann_aa_mignon_akku_2100mah_maxe.htm",
    image: `${ACCESSORY_IMAGES}219653.jpg`,
    title: "accessories.battery.title", text: "accessories.battery.text", care: "accessories.battery.care" },

  { group: "accessories.group.storage", id: "card", icon: "sdCard", product: "Thomann SD Card 32 GB Class 10 (SDHC)",
    link: "https://www.thomann.de/intl/thomann_sd_card_32_gb_class_10.htm",
    image: `${ACCESSORY_IMAGES}356476.jpg`,
    title: "accessories.card.title", text: "accessories.card.text", care: "accessories.card.care" },
  { group: "accessories.group.storage", id: "reader", icon: "cardReader", product: null, link: null, image: null,
    title: "accessories.reader.title", text: "accessories.reader.text", care: "accessories.reader.care" },

  { group: "accessories.group.other", id: "headphones", icon: "headphones", product: "Superlux HD-681",
    link: "https://www.thomann.de/intl/superlux_hd681.htm",
    image: `${ACCESSORY_IMAGES}218865.jpg`,
    title: "accessories.headphones.title", text: "accessories.headphones.text", care: "accessories.headphones.care" },
  { group: "accessories.group.other", id: "bag", icon: "bag", product: "UDG Creator Korg Electribe Hardcase",
    link: "https://www.thomann.de/intl/udg_creator_korgelectribe_hardcase.htm",
    image: `${ACCESSORY_IMAGES}455273.jpg`,
    title: "accessories.bag.title", text: "accessories.bag.text", care: "accessories.bag.care" },
];
