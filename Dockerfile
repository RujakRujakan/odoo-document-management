FROM odoo:18

USER root
RUN mkdir -p /mnt/extra-addons && chown -R odoo:odoo /mnt/extra-addons

# Copy semua modul custom
COPY --chown=odoo:odoo ./document_management_system /mnt/extra-addons/document_management_system
COPY --chown=odoo:odoo ./muk_web_appsbbar /mnt/extra-addons/muk_web_appsbbar
COPY --chown=odoo:odoo ./muk_web_chatter /mnt/extra-addons/muk_web_chatter
COPY --chown=odoo:odoo ./muk_web_colors /mnt/extra-addons/muk_web_colors
COPY --chown=odoo:odoo ./muk_web_dialog /mnt/extra-addons/muk_web_dialog
COPY --chown=odoo:odoo ./muk_web_theme /mnt/extra-addons/muk_web_theme

# Copy config
COPY ./odoo.conf /etc/odoo/odoo.conf

USER odoo
EXPOSE 8007
