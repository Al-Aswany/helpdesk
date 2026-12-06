// Copyright (c) 2016, Frappe Technologies Pvt. Ltd. and contributors
// For license information, please see license.txt

frappe.ui.form.on("HD Settings", {
  refresh: function (frm) {
    frm.fields_dict.social_links.grid.set_column_disp_in_list_view(
      "parent_label",
      false
    );
    frm.add_custom_button(__("Regenerate Search Index"), () => {
      frappe.call({
        method: "helpdesk.search_sqlite.rebuild_indexes",
        callback: function (r) {
          frappe.msgprint(__("Search indexes are being rebuilt in the background."));
        },
      });
    });
  },
});
