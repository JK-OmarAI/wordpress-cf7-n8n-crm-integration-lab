<!doctype html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Lead capture lab | BLACKWALL</title>
    <?php wp_head(); ?>
    <link rel="stylesheet" href="<?php echo esc_url(get_stylesheet_uri()); ?>">
</head>
<body>
<main>
    <header><strong>BLACKWALL</strong><span>PLAN X &nbsp;/&nbsp; LOCAL LAB</span></header>
    <div class="layout">
        <section aria-labelledby="intro">
            <p class="label">WORDPRESS &nbsp; / &nbsp; CONTACT FORM 7</p>
            <h1 id="intro">Lead capture<span>.</span></h1>
            <p class="intro">Send a test enquiry and follow it from the form to the CRM, the local inbox and an optional spreadsheet.</p>
            <h2>Delivery path</h2>
            <ol>
                <li><b>WordPress outbox</b>Stores the submission before sending it.</li>
                <li><b>n8n validation</b>Checks the webhook secret and form fields.</li>
                <li><b>CRM and email</b>Stores one lead per ID and notifies Mailpit.</li>
                <li><b>Optional Sheets copy</b>Retries separately if the sheet is unavailable.</li>
            </ol>
        </section>
        <section class="panel" aria-labelledby="form-title">
            <h2 id="form-title">New enquiry</h2>
            <p>Use fictional details and an @example.invalid address. Fields marked * are required.</p>
            <?php
            if (shortcode_exists('contact-form-7') && get_option('cf7_lab_form_id')) {
                echo do_shortcode('[contact-form-7 id="' . absint(get_option('cf7_lab_form_id')) . '"]');
            } else {
                echo '<p role="status">The lab form is unavailable. Complete the local CF7 setup first.</p>';
            }
            ?>
        </section>
    </div>
    <footer>BLACKWALL &nbsp; / &nbsp; JK &nbsp; · &nbsp; Synthetic integration lab</footer>
</main>
<?php wp_footer(); ?>
</body>
</html>
